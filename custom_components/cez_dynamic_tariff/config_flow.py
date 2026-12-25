from __future__ import annotations

import hashlib
import json
import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback

from .accounting_options import AccountingDocumentsFlow
from .band_pricing import (
    MODES,
    PRODUCT_NAMES,
    instant,
    record_change,
    snapshot,
    validate_bands,
)
from .const import (
    CONF_BASE_PRICE_KWH,
    CONF_CHEAP_THRESHOLD,
    CONF_CONFIRM_RESET,
    CONF_EXPENSIVE_THRESHOLD,
    CONF_INCLUDE_HOLIDAYS,
    CONF_NAME,
    CONF_RESET_SCHEDULES,
    CONF_SUMMER_OFFDAY_SCHEDULE,
    CONF_SUMMER_WORKDAY_SCHEDULE,
    CONF_SUPER_CHEAP_THRESHOLD,
    CONF_VERY_EXPENSIVE_THRESHOLD,
    CONF_WINTER_OFFDAY_SCHEDULE,
    CONF_WINTER_WORKDAY_SCHEDULE,
    DEFAULT_BASE_PRICE_KWH,
    DEFAULT_CHEAP_THRESHOLD,
    DEFAULT_EXPENSIVE_THRESHOLD,
    DEFAULT_INCLUDE_HOLIDAYS,
    DEFAULT_NAME,
    DEFAULT_SUPER_CHEAP_THRESHOLD,
    DEFAULT_VERY_EXPENSIVE_THRESHOLD,
    DOMAIN,
)
from .edc_source import income_statistic_id, suggest_edc_income
from .energy_preferences import async_income_in_energy
from .pricing import PROFILE_DEFAULTS, finite_number
from .pricing_options import PricingOptions
from .schedule import DEFAULT_SCHEDULES, format_schedule, parse_schedule
from .settlement import (
    SETTLEMENT_DEFAULTS,
    advance_paid_amount,
    default_period,
    month_starts,
    period_advances,
    update_advance_plan,
)

_LOGGER = logging.getLogger(__name__)

SCHEDULE_OPTIONS = (
    CONF_WINTER_WORKDAY_SCHEDULE,
    CONF_WINTER_OFFDAY_SCHEDULE,
    CONF_SUMMER_WORKDAY_SCHEDULE,
    CONF_SUMMER_OFFDAY_SCHEDULE,
)


def _validate_thresholds(user_input) -> dict[str, str]:
    """Validate threshold relationships."""
    cheap_threshold = int(user_input[CONF_CHEAP_THRESHOLD])
    super_cheap_threshold = int(user_input[CONF_SUPER_CHEAP_THRESHOLD])
    expensive_threshold = int(user_input[CONF_EXPENSIVE_THRESHOLD])
    very_expensive_threshold = int(user_input[CONF_VERY_EXPENSIVE_THRESHOLD])

    if super_cheap_threshold > cheap_threshold:
        return {"base": "super_cheap_above_cheap"}

    if cheap_threshold >= expensive_threshold:
        return {"base": "cheap_not_below_expensive"}

    if expensive_threshold >= very_expensive_threshold:
        return {"base": "expensive_not_below_very_expensive"}

    return {}


def _schedule_default(config_entry, option: str, user_input=None) -> str:
    """Return a saved schedule or the project default for the options form."""
    if user_input is not None and option in user_input:
        return str(user_input[option])

    value = config_entry.options.get(option)
    if isinstance(value, str):
        try:
            return format_schedule(parse_schedule(value, DEFAULT_SCHEDULES[option]))
        except ValueError:
            pass
    return format_schedule(DEFAULT_SCHEDULES[option])


def _validate_schedules(user_input) -> dict[str, str]:
    """Validate editable tariff schedules."""
    errors: dict[str, str] = {}
    for option in SCHEDULE_OPTIONS:
        try:
            parse_schedule(str(user_input[option]), DEFAULT_SCHEDULES[option])
        except ValueError:
            errors[option] = "invalid_schedule"

    return errors


def _option_default(config_entry, user_input, option: str, default):
    """Return a submitted, saved, configured, or default option value."""
    if user_input is not None and option in user_input:
        return user_input[option]
    if option in config_entry.options:
        return config_entry.options[option]
    if option in config_entry.data:
        return config_entry.data[option]
    return default


def _general_schema(config_entry, user_input=None) -> vol.Schema:
    """Build the general options schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_BASE_PRICE_KWH,
                default=float(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_BASE_PRICE_KWH,
                        DEFAULT_BASE_PRICE_KWH,
                    )
                ),
            ): vol.All(vol.Coerce(float), vol.Range(min=0)),
            vol.Required(
                CONF_INCLUDE_HOLIDAYS,
                default=bool(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_INCLUDE_HOLIDAYS,
                        DEFAULT_INCLUDE_HOLIDAYS,
                    )
                ),
            ): bool,
            vol.Required(
                CONF_RESET_SCHEDULES,
                default=bool(
                    user_input.get(CONF_RESET_SCHEDULES, False)
                    if user_input is not None
                    else False
                ),
            ): bool,
            vol.Required("configure_pricing", default=False): bool,
            vol.Required("import_price_list", default=False): bool,
            vol.Required("configure_accounting", default=False): bool,
        }
    )


def _thresholds_schema(config_entry, user_input=None) -> vol.Schema:
    """Build the tariff classification thresholds schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_SUPER_CHEAP_THRESHOLD,
                default=int(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_SUPER_CHEAP_THRESHOLD,
                        DEFAULT_SUPER_CHEAP_THRESHOLD,
                    )
                ),
            ): vol.Coerce(int),
            vol.Required(
                CONF_CHEAP_THRESHOLD,
                default=int(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_CHEAP_THRESHOLD,
                        DEFAULT_CHEAP_THRESHOLD,
                    )
                ),
            ): vol.Coerce(int),
            vol.Required(
                CONF_EXPENSIVE_THRESHOLD,
                default=int(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_EXPENSIVE_THRESHOLD,
                        DEFAULT_EXPENSIVE_THRESHOLD,
                    )
                ),
            ): vol.Coerce(int),
            vol.Required(
                CONF_VERY_EXPENSIVE_THRESHOLD,
                default=int(
                    _option_default(
                        config_entry,
                        user_input,
                        CONF_VERY_EXPENSIVE_THRESHOLD,
                        DEFAULT_VERY_EXPENSIVE_THRESHOLD,
                    )
                ),
            ): vol.Coerce(int),
        }
    )


def _schedules_schema(config_entry, user_input=None) -> vol.Schema:
    """Build the editable schedules schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_WINTER_WORKDAY_SCHEDULE,
                default=_schedule_default(
                    config_entry,
                    CONF_WINTER_WORKDAY_SCHEDULE,
                    user_input,
                ),
            ): str,
            vol.Required(
                CONF_WINTER_OFFDAY_SCHEDULE,
                default=_schedule_default(
                    config_entry,
                    CONF_WINTER_OFFDAY_SCHEDULE,
                    user_input,
                ),
            ): str,
            vol.Required(
                CONF_SUMMER_WORKDAY_SCHEDULE,
                default=_schedule_default(
                    config_entry,
                    CONF_SUMMER_WORKDAY_SCHEDULE,
                    user_input,
                ),
            ): str,
            vol.Required(
                CONF_SUMMER_OFFDAY_SCHEDULE,
                default=_schedule_default(
                    config_entry,
                    CONF_SUMMER_OFFDAY_SCHEDULE,
                    user_input,
                ),
            ): str,
        }
    )


class CezDynamicTariffConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ČEZ Dynamic Tariff."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        if user_input is not None:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()

            data = {
                CONF_NAME: str(user_input[CONF_NAME]),
                CONF_BASE_PRICE_KWH: float(user_input[CONF_BASE_PRICE_KWH]),
                CONF_INCLUDE_HOLIDAYS: bool(user_input[CONF_INCLUDE_HOLIDAYS]),
            }

            options = {
                CONF_BASE_PRICE_KWH: float(user_input[CONF_BASE_PRICE_KWH]),
                CONF_INCLUDE_HOLIDAYS: bool(user_input[CONF_INCLUDE_HOLIDAYS]),
                CONF_CHEAP_THRESHOLD: DEFAULT_CHEAP_THRESHOLD,
                CONF_SUPER_CHEAP_THRESHOLD: DEFAULT_SUPER_CHEAP_THRESHOLD,
                CONF_EXPENSIVE_THRESHOLD: DEFAULT_EXPENSIVE_THRESHOLD,
                CONF_VERY_EXPENSIVE_THRESHOLD: DEFAULT_VERY_EXPENSIVE_THRESHOLD,
            }

            return self.async_create_entry(
                title=str(user_input[CONF_NAME]),
                data=data,
                options=options,
            )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): str,
                vol.Required(
                    CONF_BASE_PRICE_KWH,
                    default=DEFAULT_BASE_PRICE_KWH,
                ): vol.All(vol.Coerce(float), vol.Range(min=0)),
                vol.Required(
                    CONF_INCLUDE_HOLIDAYS,
                    default=DEFAULT_INCLUDE_HOLIDAYS,
                ): bool,
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Create the options flow."""
        return CezDynamicTariffOptionsFlow(config_entry)


class CezDynamicTariffOptionsFlow(PricingOptions, AccountingDocumentsFlow, config_entries.OptionsFlow):
    """Handle integration options."""

    def __init__(self, config_entry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry
        self._pending_options = {}
        self._restore_schedules = False
        self._price_list_info = None
        self._pending_fixed_profile = None
        self._pricing_activation = None
        self._force_pricing_change = False

    async def async_step_init(self, user_input=None):
        """Open the requested task without requiring unrelated financial forms."""
        if user_input is not None:
            return await self.async_step_general(user_input)
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "tariff_strategy",
                "trial_prices",
                "regulatory_prices",
                "monthly_advances",
                "accounting",
                "accounting_history",
                "accounting_documents",
                "price_list",
                "dashboard",
                "general",
            ],
        )

    async def async_step_tariff_strategy(self, user_input=None):
        """Vybere strategii a explicitní začátek smlouvy; import ji sám nemění.

        Čas s offsetem je jednoznačný i při přechodu zimního času. Prázdný čas
        znamená uložení nyní. Nová volba nahrazuje dosud nenastalý plán.
        Původní volba skutečného ocenění / zkušební simulace zůstane zachována.
        """
        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        profiles = self._config_entry.options.get("fixed_price_profiles", [])
        errors = {}
        if user_input is not None:
            now = dt_util.utcnow()
            try:
                activation = instant(user_input["activate_at"]) if user_input.get("activate_at") else now
                if activation < now:
                    raise ValueError("activation_in_past")
                mode = user_input["tariff_mode"]
                if mode not in MODES:
                    raise ValueError("invalid_tariff_mode")
                if mode == "fixed_bands":
                    profile = next((p for p in profiles if p["id"] == user_input.get("fixed_profile_id")), None)
                    if profile is None:
                        raise ValueError("fixed_profile_missing")
                    validate_bands(profile["schedules"])
                    local = activation.astimezone(dt_util.get_time_zone(self.hass.config.time_zone))
                    if local.date().isoformat() < max(profile["trade_effective"], profile["distribution_effective"]):
                        raise ValueError("future_price_list")
                self._pending_options.update({"tariff_mode": mode})
                if user_input.get("fixed_profile_id"):
                    self._pending_options["fixed_profile_id"] = user_input["fixed_profile_id"]
                self._pricing_activation = activation if user_input.get("activate_at") else None
                self._force_pricing_change = True
                return self._finish_options()
            except (ValueError, KeyError) as err:
                errors["base"] = str(err) if str(err) in (
                    "activation_in_past", "fixed_profile_missing", "future_price_list",
                    "invalid_tariff_mode", "incomplete_price_list", "unsupported_price_list") else "invalid_activation"
        schema = {
            vol.Required("tariff_mode", default=_option_default(self._config_entry, user_input, "tariff_mode", "percentage")):
                selector.SelectSelector(selector.SelectSelectorConfig(options=list(MODES), translation_key="tariff_mode")),
            vol.Optional("activate_at", default=""): str,
        }
        if profiles:
            schema[vol.Optional("fixed_profile_id", description={"suggested_value": self._config_entry.options.get("fixed_profile_id", profiles[-1]["id"])})] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=[{"value": p["id"], "label": f"{PRODUCT_NAMES.get(p['product'], p['product'])} · {p['trade_effective']} · {p['distribution_rate']} · {p['breaker']}"} for p in profiles]))
        return self.async_show_form(step_id="tariff_strategy", data_schema=vol.Schema(schema), errors=errors)

    async def async_step_dashboard(self, user_input=None):
        """Link to the helper while preserving the native settings menu."""
        from .dashboard import PANEL_PATH

        if user_input is not None:
            return await self.async_step_init()
        return self.async_show_form(
            step_id="dashboard",
            data_schema=vol.Schema({}),
            description_placeholders={
                "url": f"/{PANEL_PATH}?entry_id={self._config_entry.entry_id}"
            },
        )

    def _accounting_values(self):
        from homeassistant.util import dt as dt_util

        values = {
            **SETTLEMENT_DEFAULTS,
            **self._config_entry.options,
            **self._pending_options,
        }
        start, end = default_period(dt_util.now().date())
        values["billing_start"] = values["billing_start"] or start
        values["billing_end"] = values["billing_end"] or end
        return values

    async def async_step_general(self, user_input=None):
        """Configure general tariff options."""
        if user_input is not None:
            if user_input.get("configure_accounting"):
                self._pending_options = {}
                return await self.async_step_accounting()
            if user_input.get("import_price_list"):
                # Import changes only new price-profile values. Original entity
                # settings and schedules must remain exactly as saved.
                self._pending_options = {}
                return await self.async_step_price_list()
            self._pending_options = {
                CONF_BASE_PRICE_KWH: float(user_input[CONF_BASE_PRICE_KWH]),
                CONF_INCLUDE_HOLIDAYS: bool(user_input[CONF_INCLUDE_HOLIDAYS]),
                CONF_RESET_SCHEDULES: bool(user_input[CONF_RESET_SCHEDULES]),
                "configure_pricing": bool(user_input.get("configure_pricing", False)),
            }
            return await self.async_step_thresholds()

        return self.async_show_form(
            step_id="general",
            data_schema=_general_schema(self._config_entry),
        )

    async def async_step_thresholds(self, user_input=None):
        """Configure tariff classification thresholds."""
        if user_input is not None:
            errors = _validate_thresholds(user_input)
            if errors:
                return self.async_show_form(
                    step_id="thresholds",
                    data_schema=_thresholds_schema(self._config_entry, user_input),
                    errors=errors,
                )

            self._pending_options.update(
                {
                    CONF_CHEAP_THRESHOLD: int(user_input[CONF_CHEAP_THRESHOLD]),
                    CONF_SUPER_CHEAP_THRESHOLD: int(
                        user_input[CONF_SUPER_CHEAP_THRESHOLD]
                    ),
                    CONF_EXPENSIVE_THRESHOLD: int(user_input[CONF_EXPENSIVE_THRESHOLD]),
                    CONF_VERY_EXPENSIVE_THRESHOLD: int(
                        user_input[CONF_VERY_EXPENSIVE_THRESHOLD]
                    ),
                }
            )

            if self._pending_options[CONF_RESET_SCHEDULES]:
                return await self.async_step_reset_schedules()
            return await self.async_step_schedules()

        return self.async_show_form(
            step_id="thresholds",
            data_schema=_thresholds_schema(self._config_entry),
        )

    async def async_step_schedules(self, user_input=None):
        """Configure all four editable tariff schedules."""
        if user_input is not None:
            errors = _validate_schedules(user_input)
            if errors:
                return self.async_show_form(
                    step_id="schedules",
                    data_schema=_schedules_schema(self._config_entry, user_input),
                    errors=errors,
                )

            self._pending_options.update(
                {
                    option: format_schedule(
                        parse_schedule(
                            str(user_input[option]),
                            DEFAULT_SCHEDULES[option],
                        )
                    )
                    for option in SCHEDULE_OPTIONS
                }
            )
            return await self._pricing_or_finish()

        return self.async_show_form(
            step_id="schedules",
            data_schema=_schedules_schema(self._config_entry),
        )

    async def async_step_reset_schedules(self, user_input=None):
        """Confirm restoring all project default schedules."""
        if user_input is not None:
            if not user_input[CONF_CONFIRM_RESET]:
                return self.async_show_form(
                    step_id="reset_schedules",
                    data_schema=vol.Schema(
                        {vol.Required(CONF_CONFIRM_RESET, default=False): bool}
                    ),
                    errors={"base": "confirm_reset"},
                )

            options = dict(self._config_entry.options)
            options.update(self._pending_options)
            options.pop(CONF_RESET_SCHEDULES, None)
            for option in SCHEDULE_OPTIONS:
                options.pop(option, None)
            self._pending_options = options
            self._restore_schedules = True
            return await self._pricing_or_finish()

        return self.async_show_form(
            step_id="reset_schedules",
            data_schema=vol.Schema(
                {vol.Required(CONF_CONFIRM_RESET, default=False): bool}
            ),
        )

    async def _pricing_or_finish(self):
        if self._pending_options.get("configure_pricing"):
            return await self.async_step_pricing()
        return self._finish_options()

    async def async_step_pricing(self, user_input=None):
        """Select existing HDO entities; retain all original entities unchanged."""
        from homeassistant.helpers import selector

        keys = (
            "pricing_enabled",
            "dynamic_pricing",
            "include_standing_fees",
            "distribution_rate",
            "breaker_amperes",
            "breaker_phases",
            "hdo_entity",
            "hdo_schedule_entity",
            "hdo_valid_entity",
            "import_energy_entity",
            "annual_import_kwh",
        )
        errors = {}
        if user_input is not None:
            for key in ("breaker_amperes", "annual_import_kwh"):
                value = finite_number(user_input.get(key))
                if (
                    value is None
                    or value < 0
                    or (key == "breaker_amperes" and value == 0)
                ):
                    errors[key] = "invalid_price"
            if user_input["pricing_enabled"]:
                for key in ("hdo_entity", "hdo_schedule_entity", "hdo_valid_entity"):
                    if not user_input.get(key) or not self.hass.states.get(
                        user_input[key]
                    ):
                        errors[key] = "missing_entity"
                meter = user_input.get("import_energy_entity")
                if meter:
                    state = self.hass.states.get(meter)
                    if state is None or state.attributes.get(
                        "unit_of_measurement"
                    ) not in ("Wh", "kWh", "MWh"):
                        errors["import_energy_entity"] = "invalid_energy_entity"
            if not errors:
                self._pending_options.update(
                    {key: user_input.get(key, PROFILE_DEFAULTS[key]) for key in keys}
                )
                return await self.async_step_price_rates()
        schema = {}
        for key in keys:
            default = _option_default(
                self._config_entry, user_input, key, PROFILE_DEFAULTS[key]
            )
            if key.endswith("entity"):
                if not default:
                    prefixes = {
                        "hdo_entity": "binary_sensor.cez_hdo_lowtariffactive_",
                        "hdo_schedule_entity": "sensor.cez_hdo_schedule_",
                        "hdo_valid_entity": "binary_sensor.cez_hdo_data_valid_",
                    }
                    candidates = [
                        state.entity_id
                        for state in self.hass.states.async_all()
                        if (
                            key in prefixes
                            and state.entity_id.startswith(prefixes[key])
                        )
                        or (
                            key == "import_energy_entity"
                            and "total_energy_import" in state.entity_id
                            and state.attributes.get("device_class") == "energy"
                        )
                    ]
                    if len(candidates) == 1:
                        default = candidates[0]
                domain = (
                    "binary_sensor"
                    if key in ("hdo_entity", "hdo_valid_entity")
                    else "sensor"
                )
                schema[
                    vol.Optional(
                        key, description={"suggested_value": default} if default else {}
                    )
                ] = selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=domain)
                )
            elif isinstance(PROFILE_DEFAULTS[key], bool):
                schema[vol.Required(key, default=default)] = bool
            elif key == "distribution_rate":
                schema[vol.Required(key, default=default)] = str
            elif key == "breaker_phases":
                schema[vol.Required(key, default=default)] = vol.All(
                    vol.Coerce(int), vol.In((1, 3))
                )
            else:
                schema[vol.Required(key, default=default)] = vol.All(
                    vol.Coerce(float), vol.Range(min=0)
                )
        return self.async_show_form(
            step_id="pricing", data_schema=vol.Schema(schema), errors=errors
        )

    async def async_step_price_list(self, user_input=None):
        """Upload a ČEZ PDF or read its public HTTPS URL, then review rates."""
        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        from .price_list import PriceListError
        from .price_list_import import async_import_price_list

        errors = {}
        if user_input is not None:
            has_file = bool(user_input.get("price_list_file"))
            has_url = bool(str(user_input.get("price_list_url", "")).strip())
            annual = finite_number(user_input["annual_import_kwh"])
            if annual is None or annual < 0:
                errors["annual_import_kwh"] = "invalid_price"
            elif has_file == has_url:
                errors["base"] = "choose_one_price_list_source"
            else:
                try:
                    imported, source = await async_import_price_list(
                        self.hass, user_input
                    )
                    # Historická administrace ukládá jedinou sazbu NT/VT.
                    # Pásmový produkt do ní nelze převést beze ztráty časové
                    # mapy; odmítnutí zachová historické i aktivní podklady.
                    if getattr(self, "_import_historical", False) and imported.schedules is not None:
                        raise PriceListError("historical_dynamic_price_list")
                    if (
                        max(imported.trade_effective, imported.distribution_effective)
                        > dt_util.now().date().isoformat() and imported.product == "standard"
                    ):
                        raise PriceListError("future_price_list")
                except PriceListError as err:
                    errors["base"] = str(err)
                else:
                    if imported.schedules is not None:
                        self._pending_fixed_profile = {
                            "product": imported.product, "schedules": imported.schedules,
                            "rates": {"other_kwh": self._config_entry.options.get("other_kwh", 0.0),
                                      "other_monthly": self._config_entry.options.get("other_monthly", 0.0), **imported.rates},
                            "trade_effective": imported.trade_effective,
                            "distribution_effective": imported.distribution_effective,
                            "source": source, "sha256": imported.digest,
                            "imported_at": dt_util.utcnow().isoformat(),
                            "distribution_rate": user_input["distribution_rate"],
                            "breaker": f"{user_input['breaker_phases']}×{user_input['breaker_amperes']} A",
                            "breaker_amperes": user_input["breaker_amperes"],
                            "breaker_phases": user_input["breaker_phases"],
                            "poze_estimated": imported.poze_estimated,
                            "annual_import_kwh": annual,
                        }
                        return await self.async_step_fixed_price_review()
                    self._price_list_info = {
                        "source": source,
                        "rate": user_input["distribution_rate"],
                        "breaker": f"{user_input['breaker_phases']}×{user_input['breaker_amperes']} A",
                        "trade_effective": imported.trade_effective,
                        "distribution_effective": imported.distribution_effective,
                        "poze_estimated": "yes" if imported.poze_estimated else "no",
                    }
                    self._pending_options.update(imported.rates)
                    self._pending_options.update(
                        {
                            k: user_input[k]
                            for k in (
                                "distribution_rate",
                                "breaker_amperes",
                                "breaker_phases",
                                "annual_import_kwh",
                            )
                        }
                    )
                    self._pending_options.update(
                        {
                            # Parser ověřil distribuční území přímo v PDF.
                            "distribution_operator": "ČEZ",
                            "price_list_source": source,
                            "price_list_sha256": imported.digest,
                            "price_list_trade_effective": imported.trade_effective,
                            "price_list_distribution_effective": imported.distribution_effective,
                            "price_list_imported_at": dt_util.utcnow().isoformat(),
                            "price_list_poze_estimated": imported.poze_estimated,
                        }
                    )
                    return await self.async_step_price_list_review()
        schema = {
            vol.Optional("price_list_file"): selector.FileSelector(
                selector.FileSelectorConfig(accept=".pdf,application/pdf")
            ),
            vol.Optional("price_list_url"): str,
            vol.Required(
                "distribution_rate",
                default=_option_default(
                    self._config_entry, user_input, "distribution_rate", "D57d"
                ),
            ): str,
            vol.Required(
                "breaker_amperes",
                default=_option_default(
                    self._config_entry, user_input, "breaker_amperes", 25
                ),
            ): vol.All(vol.Coerce(int), vol.Range(min=1, max=1000)),
            vol.Required(
                "breaker_phases",
                default=_option_default(
                    self._config_entry, user_input, "breaker_phases", 3
                ),
            ): vol.All(vol.Coerce(int), vol.In((1, 3))),
            vol.Required(
                "annual_import_kwh",
                default=_option_default(
                    self._config_entry, user_input, "annual_import_kwh", 0.0
                ),
            ): vol.All(vol.Coerce(float), vol.Range(min=0)),
        }
        return self.async_show_form(
            step_id="price_list",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"cez_website": "https://www.cez.cz"},
        )

    async def async_step_price_list_review(self, user_input=None):
        """Confirm/edit the parsed VAT-inclusive rates before saving."""
        if getattr(self, "_import_historical", False):
            return await self._historical_import_review()
        return await self.async_step_price_rates(user_input)

    async def async_step_fixed_price_review(self, user_input=None):
        """Uloží až potvrzený neměnný profil; standardní ceník a režim ponechá.

        Regulované položky lze opravit, rozvrhy se zobrazí celé z PDF.
        Oprava částek vytvoří jinou revizi i při shodném zdrojovém PDF.
        """
        profile = self._pending_fixed_profile
        errors = {}
        if user_input is not None:
            for key in profile["rates"]:
                value = finite_number(user_input.get(key))
                if value is None or value < 0:
                    errors[key] = "invalid_price"
            if not user_input.get("confirm_price_list"):
                errors["base"] = "confirm_price_list"
            if not errors:
                profile = {**profile, "rates": {k: float(user_input[k]) for k in profile["rates"]}}
                profile["rates_edited"] = profile["rates"] != self._pending_fixed_profile["rates"]
                payload = json.dumps(profile, sort_keys=True, ensure_ascii=False).encode()
                profile["id"] = hashlib.sha256(payload).hexdigest()
                profiles = list(self._config_entry.options.get("fixed_price_profiles", []))
                profiles.append(profile)
                self._pending_options["fixed_price_profiles"] = profiles
                return self._finish_options()
        def clock(minute):
            return f"{minute // 60:02d}:{minute % 60:02d}"
        labels = dict(zip(SCHEDULE_OPTIONS, ("Říjen–březen: pracovní dny", "Říjen–březen: víkendy a svátky",
                                             "Duben–září: pracovní dny", "Duben–září: víkendy a svátky"), strict=True))
        bands = "\n\n".join(f"**{labels[key]}**: " + ", ".join(
            f"{clock(r['start_minute'])}–{clock(r['end_minute'])}: {r['price_kwh']:.3f} Kč/kWh"
            for r in rows) for key, rows in profile["schedules"].items())
        schema = {vol.Required(k, default=(user_input or {}).get(k, v)): vol.All(vol.Coerce(float), vol.Range(min=0))
                  for k, v in profile["rates"].items()}
        schema[vol.Required("confirm_price_list", default=False)] = bool
        return self.async_show_form(step_id="fixed_price_review", data_schema=vol.Schema(schema), errors=errors,
            description_placeholders={"bands": bands, "product": PRODUCT_NAMES.get(profile["product"], profile["product"]), "source": profile["source"],
                "trade_effective": profile["trade_effective"], "distribution_effective": profile["distribution_effective"],
                "rate": profile["distribution_rate"], "breaker": profile["breaker"]})

    async def async_step_price_rates(self, user_input=None):
        """All component prices include VAT and are freely editable."""
        keys = [
            k
            for k, v in PROFILE_DEFAULTS.items()
            if isinstance(v, float) and k != "annual_import_kwh"
        ]
        errors = {}
        if user_input is not None:
            errors = {
                k: "invalid_price"
                for k in keys
                if finite_number(user_input.get(k)) is None or float(user_input[k]) < 0
            }
            if not errors:
                if self._price_list_info and not user_input.get("confirm_price_list"):
                    errors["base"] = "confirm_price_list"
                else:
                    self._pending_options.update(
                        {k: float(user_input[k]) for k in keys}
                    )
                    if self._price_list_info:
                        self._pending_options["price_list_rates_edited"] = any(
                            float(user_input[k])
                            != self._pending_imported_rates.get(k, float(user_input[k]))
                            for k in keys
                        )
                    elif self._config_entry.options.get("price_list_sha256"):
                        self._pending_options["price_list_rates_edited"] = bool(
                            self._config_entry.options.get("price_list_rates_edited")
                        ) or any(
                            float(user_input[k])
                            != self._config_entry.options.get(k, PROFILE_DEFAULTS[k])
                            for k in keys
                        )
                    return self._finish_options()
        if self._price_list_info and not hasattr(self, "_pending_imported_rates"):
            self._pending_imported_rates = {
                k: self._pending_options[k] for k in keys if k in self._pending_options
            }
        schema = vol.Schema(
            {
                vol.Required(
                    k,
                    default=(
                        user_input[k]
                        if user_input and k in user_input
                        else self._pending_options.get(
                            k,
                            _option_default(
                                self._config_entry, None, k, PROFILE_DEFAULTS[k]
                            ),
                        )
                    ),
                ): vol.All(vol.Coerce(float), vol.Range(min=0))
                for k in keys
            }
        )
        if self._price_list_info:
            schema = schema.extend(
                {vol.Required("confirm_price_list", default=False): bool}
            )
        return self.async_show_form(
            step_id="price_list_review" if self._price_list_info else "price_rates",
            data_schema=schema,
            errors=errors,
            description_placeholders=self._price_list_info or {},
        )

    async def async_step_accounting(self, user_input=None):
        """Independent accounting options preserve original schedules and IDs."""
        from datetime import date

        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        keys = (
            "accounting_enabled",
            "billing_start",
            "billing_end",
            "dynamic_start",
            "dynamic_contract_mode",
            "current_price_start",
            "accounting_energy_entity",
            "deduct_shared_income",
            "shared_income_entity",
            "historical_cost_entity",
        )
        defaults = dict(SETTLEMENT_DEFAULTS)
        defaults["billing_start"], defaults["billing_end"] = default_period(
            dt_util.now().date()
        )
        defaults["current_price_start"] = self._config_entry.options.get(
            "price_list_trade_effective", ""
        )
        errors = {}
        if user_input is not None:
            try:
                start, end = (
                    date.fromisoformat(user_input["billing_start"]),
                    date.fromisoformat(user_input["billing_end"]),
                )
                if not start < end or (end - start).days > 370:
                    raise ValueError
                for key in ("dynamic_start", "current_price_start"):
                    if user_input.get(key):
                        date.fromisoformat(user_input[key])
            except (KeyError, ValueError, TypeError):
                errors["base"] = "invalid_accounting_dates"
            else:
                from .accounting_documents import records

                effective = user_input.get("current_price_start") or self._config_entry.options.get(
                    "price_list_trade_effective", ""
                )
                if effective and any(r["end"] >= effective for r in records(
                    self._config_entry.options.get("historical_profiles", "[]")
                )):
                    errors["current_price_start"] = "current_price_overlap"
            if user_input.get(
                "accounting_enabled"
            ) and not self._config_entry.options.get("pricing_enabled"):
                errors["base"] = "pricing_required"
            for key in ("historical_cost_entity", "shared_income_entity"):
                entity = user_input.get(key)
                state = self.hass.states.get(entity) if entity else None
                if entity and (
                    state is None
                    or not (
                        state.attributes.get("energy_revenue_statistic_id")
                        or state.attributes.get("unit_of_measurement") == "CZK"
                    )
                ):
                    errors[key] = "invalid_monetary_entity"
            if user_input.get("deduct_shared_income") and not user_input.get(
                "shared_income_entity"
            ):
                errors["shared_income_entity"] = "missing_entity"
            energy = user_input.get("accounting_energy_entity")
            energy_state = self.hass.states.get(energy) if energy else None
            if energy and (
                energy_state is None
                or energy_state.attributes.get("unit_of_measurement")
                not in ("Wh", "kWh", "MWh")
            ):
                errors["accounting_energy_entity"] = "invalid_energy_entity"
            if not errors:
                self._pending_options.update(
                    {k: user_input.get(k, defaults[k]) for k in keys}
                )
                return self._finish_options()
        schema = {}
        proposed_income = suggest_edc_income(self.hass.states.async_all("sensor"))
        selected_income = _option_default(
            self._config_entry, user_input, "shared_income_entity", ""
        )
        if not selected_income and user_input is None:
            selected_income = proposed_income or ""
        income_in_energy = await async_income_in_energy(
            self.hass,
            income_statistic_id(self.hass.states.get(selected_income), selected_income),
        )
        warning = ""
        if income_in_energy is not False:
            from homeassistant.helpers.translation import async_get_translations

            translations = await async_get_translations(
                self.hass, self.hass.config.language, "options", [DOMAIN]
            )
            key = (
                "sharing_already_in_energy"
                if income_in_energy
                else "energy_preferences_unavailable"
            )
            warning = translations[f"component.{DOMAIN}.options.error.{key}"]
        for key in keys:
            value = _option_default(self._config_entry, user_input, key, defaults[key])
            if key == "shared_income_entity" and not value and user_input is None:
                value = proposed_income or ""
            marker = (
                vol.Required(key, default=value)
                if key
                not in (
                    "dynamic_start",
                    "current_price_start",
                    "historical_cost_entity",
                    "shared_income_entity",
                    "accounting_energy_entity",
                )
                else vol.Optional(
                    key, description={"suggested_value": value} if value else {}
                )
            )
            if key.endswith("entity"):
                schema[marker] = selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor")
                )
            elif key in (
                "billing_start",
                "billing_end",
                "dynamic_start",
                "current_price_start",
            ):
                schema[marker] = selector.DateSelector()
            elif key == "advance_mode":
                schema[marker] = selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["annual", "monthly"], translation_key="advance_mode"
                    )
                )
            elif key == "dynamic_contract_mode":
                schema[marker] = selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["unknown", "regular", "trial"],
                        translation_key="dynamic_contract_mode",
                    )
                )
            else:
                schema[marker] = bool
        return self.async_show_form(
            step_id="accounting",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={"energy_sharing_warning": warning},
        )

    async def async_step_monthly_advances(self, user_input=None):
        """One page: common or individual amounts and every payment confirmation."""
        from datetime import date

        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        values = self._accounting_values()
        start, end = (
            date.fromisoformat(values[k]) for k in ("billing_start", "billing_end")
        )
        months = list(month_starts(start, end))
        rows = {
            r["month"]: r
            for r in period_advances(values["monthly_advances"], start, end)
        }
        errors = {}
        if user_input is not None:
            try:
                changes = update_advance_plan(values, user_input, dt_util.now().date())
            except (ValueError, KeyError, TypeError) as exc:
                field = str(exc)
                errors[
                    field
                    if field == "common_amount" or field.startswith("month_")
                    else "base"
                ] = "invalid_advances"
            else:
                self._pending_options.update(changes)
                return self._finish_options()

        amounts = {r["amount"] for r in rows.values()}
        saved_same = self._config_entry.options.get(
            "advance_same_amount", len(amounts) <= 1
        )
        if len(amounts) > 1:
            saved_same = False
        saved_common = values.get("advance_common_amount")
        if saved_common is None and len(amounts) == 1:
            saved_common = next(iter(amounts))
        submitted = user_input or {}
        same = bool(submitted.get("same_amount", saved_same))
        common = submitted.get("common_amount", saved_common)
        number = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=1e9,
                step=0.01,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="Kč",
            )
        )
        schema = {
            vol.Required("same_amount", default=same): bool,
            vol.Optional(
                "common_amount",
                description={"suggested_value": common} if common is not None else {},
            ): number,
            vol.Required(
                "automatic_advances",
                default=bool(
                    submitted.get("automatic_advances", values["automatic_advances"])
                ),
            ): bool,
        }
        placeholders = {"start": start.isoformat(), "end": end.isoformat()}
        for i, month in enumerate(months, 1):
            row = rows.get(month.strftime("%Y-%m"))
            placeholders[f"month_{i}"] = month.strftime("%m/%Y")
            for suffix, saved in (
                ("amount", row["amount"] if row else None),
                ("paid_amount", advance_paid_amount(row) if row else None),
            ):
                key = f"month_{i}_{suffix}"
                value = submitted.get(key, saved)
                schema[
                    vol.Optional(
                        key,
                        description={"suggested_value": value}
                        if value is not None
                        else {},
                    )
                ] = number
            schema[
                vol.Required(
                    f"month_{i}_confirm",
                    default=bool(submitted.get(f"month_{i}_confirm", False)),
                )
            ] = bool
        return self.async_show_form(
            step_id="monthly_advances",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_accounting_history(self, user_input=None):
        """History already backfills automatically; a supplier total is optional."""
        return self.async_show_menu(
            step_id="accounting_history",
            menu_options=["history_auto", "history_reading"],
        )

    async def async_step_history_auto(self, user_input=None):
        """Automatické čtení zachová základ, vypnutí vyžaduje výslovný souhlas.

        Prázdné potvrzení ani zrušení formuláře nesmí ztratit odečet.
        Samotné energie/částky ponecháme pro audit; vyřadí se jen datum.
        """
        from homeassistant.helpers import selector

        if user_input is not None:
            if user_input.get("disable_reference", False):
                self._pending_options["reference_date"] = ""
            return self._finish_options()
        return self.async_show_form(step_id="history_auto", data_schema=vol.Schema({
            vol.Optional("disable_reference", default=False): selector.BooleanSelector(),
        }))

    async def async_step_history_reading(self, user_input=None):
        """Reuse a verified cumulative invoice/app total exactly once."""
        from datetime import date

        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        values = self._accounting_values()
        errors = {}
        if user_input is not None:
            try:
                day = date.fromisoformat(user_input["reference_date"])
                if (
                    not date.fromisoformat(values["billing_start"])
                    <= day
                    <= min(
                        date.fromisoformat(values["billing_end"]), dt_util.now().date()
                    )
                ):
                    raise ValueError
                energy, cost = (
                    finite_number(user_input.get(k))
                    for k in ("reference_energy", "reference_cost")
                )
                if energy is None or cost is None or energy < 0 or cost < 0:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_accounting_history"
            else:
                self._pending_options.update(
                    reference_date=day.isoformat(),
                    reference_energy=energy,
                    reference_cost=cost,
                    reference_period_start=values["billing_start"],
                )
                # Původ nikdy neodhadujeme z částky. Nové ruční potvrzení je
                # ručně ověřený základ; starší shodný záznam zachová původ.
                if any(self._pending_options[k] != values[k] for k in ("reference_date", "reference_energy", "reference_cost", "reference_period_start")):
                    self._pending_options["reference_source"] = "manual_verified"
                return self._finish_options()
        valid_saved = bool(
            values["reference_date"]
            and values["reference_period_start"] == values["billing_start"]
        )
        schema = {}
        for key in ("reference_date", "reference_energy", "reference_cost"):
            value = (user_input or {}).get(key, values[key] if valid_saved else None)
            marker = vol.Required(
                key, description={"suggested_value": value} if value is not None else {}
            )
            schema[marker] = (
                selector.DateSelector()
                if key == "reference_date"
                else vol.All(vol.Coerce(float), vol.Range(min=0))
            )
        return self.async_show_form(
            step_id="history_reading",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "start": values["billing_start"],
                "end": values["billing_end"],
            },
        )

    def _finish_options(self):
        """Merge submitted values with existing options and finish the flow."""
        options = dict(self._config_entry.options)
        options.update(self._pending_options)
        options.pop(CONF_RESET_SCHEDULES, None)
        options.pop("configure_pricing", None)
        if self._restore_schedules:
            for option in SCHEDULE_OPTIONS:
                options.pop(option, None)
        from homeassistant.util import dt as dt_util

        billing = getattr(getattr(self._config_entry, "runtime_data", None), "billing", None)
        archive_revision = getattr(getattr(billing, "settlement", None), "_cost_revision", None)
        old_prices = {**self._config_entry.data, **self._config_entry.options}
        new_prices = {**self._config_entry.data, **options}
        if (not self._force_pricing_change and snapshot(old_prices, PROFILE_DEFAULTS) != snapshot(new_prices, PROFILE_DEFAULTS)
                and any(instant(e["starts_at"]) > dt_util.utcnow() for e in old_prices.get("pricing_events", []))):
            # Nahrání nevybraného profilu je povolené; jiná změna ceny nesmí
            # nepozorovaně uskutečnit nebo přepsat naplánovanou smluvní změnu.
            return self.async_abort(reason="pricing_activation_pending")
        recorded = record_change(
            {**self._config_entry.data, **self._config_entry.options},
            {**self._config_entry.data, **options}, PROFILE_DEFAULTS, dt_util.utcnow(),
            self._pricing_activation,
            archive_revision,
            self._force_pricing_change,
            getattr(getattr(billing, "settlement", None), "_archive_source_identity", None),
        )
        if "pricing_events" in recorded:
            options["pricing_events"] = recorded["pricing_events"]
        changed = sorted(k for k in options.keys() | self._config_entry.options.keys()
                         if options.get(k) != self._config_entry.options.get(k))
        if changed:
            # Audit uvádí názvy polí a původ, nikoli soukromé částky či token.
            _LOGGER.info("Accounting/options saved entry=%s source=options_flow fields=%s",
                         getattr(self._config_entry, "entry_id", "test"), changed)
        return self.async_create_entry(title="", data=options)
