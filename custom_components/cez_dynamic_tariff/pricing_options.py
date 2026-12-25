"""Nastavení ročních cen a obchodní složky zkušebního tarifu v Home Assistantu."""

import json
from datetime import date, datetime, timedelta

import voluptuous as vol

from .band_pricing import settings_at
from .pricing import PROFILE_DEFAULTS, finite_number
from .regulatory import (
    DISTRIBUTORS,
    PRAGUE,
    RATE_FIELDS,
    active_row,
    apply_rates,
    build_offer,
    identity,
    load_periods,
    midnight,
    offer_key,
    offer_period,
)


class PricingOptions:
    """Náhled a potvrzení se opírají o stejný profil a stejnou revizi."""

    async def async_step_trial_prices(self, user_input=None):
        """Nastaví váhu pro účtování simulace od okamžiku uložení.

        Doplňková váha NT se určuje z VT. Vlastní koeficient platí pouze
        pro zde zvolenou sazbu. Výchozí volba zachovává starší nastavení.
        """
        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        options = {**self._config_entry.data, **self._config_entry.options}
        values = settings_at(options, PROFILE_DEFAULTS, dt_util.utcnow())
        values = apply_rates(options, values, dt_util.utcnow())
        rate = values["distribution_rate"].strip().upper()
        weight = values.get("trial_weight_vt")
        if rate != values.get("trial_weight_rate", "").upper():
            weight = 14.0 if rate == "D57D" else None
        errors = {}
        if user_input is not None:
            product = user_input["percentage_product"]
            chosen = finite_number(user_input.get("trial_weight_vt"))
            if product == "trial" and (
                (chosen is None and values["trade_vt"] != values["trade_nt"])
                or (chosen is not None and not 0 <= chosen <= 100)
            ):
                errors["trial_weight_vt"] = "invalid_trial_weight"
            else:
                self._pending_options.update({
                    "percentage_product": product,
                    "trial_weight_vt": chosen if product == "trial" else None,
                    "trial_weight_rate": rate if product == "trial" else "",
                })
                return self._finish_options()
        return self.async_show_form(
            step_id="trial_prices",
            data_schema=vol.Schema({
                vol.Required("percentage_product", default=values.get("percentage_product", "custom")):
                    selector.SelectSelector(selector.SelectSelectorConfig(
                        options=["custom", "trial"], translation_key="percentage_product")),
                vol.Optional("trial_weight_vt", description={"suggested_value": weight} if weight is not None else {}):
                    vol.Coerce(float),
            }),
            description_placeholders={
                "rate": values["distribution_rate"],
                "source": "https://github.com/79thales/cez-dynamic-tariff/issues/12",
            },
            errors=errors,
        )

    async def async_step_regulatory_prices(self, user_input=None):
        """Vyžádá potvrzení distribučního území z faktury."""
        from homeassistant.helpers import selector

        if user_input is not None:
            self._regulatory_operator = user_input["operator"]
            self._regulatory_periods = await self.hass.async_add_executor_job(load_periods)
            # Při souběžné editaci od otevření formuláře se zobrazí nový náhled.
            return await self.async_step_regulatory_review()
        options = self._config_entry.options
        operator = options.get("regulatory_notice_operator") or options.get("distribution_operator", "")
        return self.async_show_form(
            step_id="regulatory_prices",
            data_schema=vol.Schema({
                vol.Required("operator", description={"suggested_value": operator} if operator else {}):
                    selector.SelectSelector(selector.SelectSelectorConfig(options=[
                        {"value": key, "label": label} for key, label in DISTRIBUTORS.items()
                    ])),
            }),
        )

    async def async_step_regulatory_review(self, user_input=None):
        """Porovná částky a zapíše časovou revizi až po potvrzení.

        Budoucí potvrzení přežije restart bez samostatného zápisu o půlnoci.
        Návrat ruší jen budoucí záznamy stejného profilu nebo od nynějška
        obnoví smluvní hodnoty. Vznikne další záznam kvůli historii.
        """
        from homeassistant.helpers import selector
        from homeassistant.util import dt as dt_util

        now = dt_util.utcnow()
        today = now.astimezone(PRAGUE).date()
        operator = self._regulatory_operator
        target, period = offer_period(self._regulatory_periods, today)
        options = {**self._config_entry.data, **self._config_entry.options}
        effective = midnight(date.fromisoformat(period["valid_from"])) if period else now
        values = settings_at(options, PROFILE_DEFAULTS, max(now, effective))
        values = {**values, "distribution_operator": operator}
        fixed = values.get("fixed_profile") if values["tariff_mode"] == "fixed_bands" else None
        # Pevné ceníky importujeme jen pro ČEZ. Odlišný jistič či sazbu
        # vyřeší uživatel podle faktury dřív, než potvrdí společný překryv.
        mismatch = fixed and (
            operator != "ČEZ" or identity(values, operator) != identity(fixed, operator)
        )
        # Dříve schválený převod je výchozí sazba i pro další rok, přestože
        # vlastní ceník stále eviduje původní označení kvůli své historii.
        mapped = apply_rates(options, values, max(now, effective - timedelta(microseconds=1)))
        offer = None if mismatch else build_offer(period, mapped, operator)
        matching = identity(values, operator)
        if offer:
            offer["identity"] = matching
        key = offer_key(period, values, operator, target)
        current = apply_rates(options, {**values, **(fixed or {}).get("rates", {})}, now, fixed=fixed)
        active = active_row(options, values, now)
        existing = list(options.get("regulatory_events", ()))
        pending = [
            row for row in existing if row["identity"] == matching
            and datetime.fromisoformat(row["starts_at"]) > now
        ]
        can_restore = bool(pending or (active and active["rates"]))
        already_scheduled = bool(offer and any(
            row["id"] == offer["id"] and row["rates"] == offer["rates"]
            and row["identity"] == matching for row in ([active] if active else []) + pending
        ))
        actions = ["later", "keep"]
        changes = "Pro zvolený profil chybí ověřený výměr nebo údaje o sazbě a jističi."
        if mismatch:
            changes = "Území, sazba nebo jistič pevného ceníku se liší od standardního profilu."
        if offer:
            if not already_scheduled:
                actions.insert(0, "apply")
                if date.fromisoformat(period["valid_from"]) < today:
                    actions.insert(1, "apply_from_start")
            lines = [
                f"- {label} ({unit}): {current[k]:.{places}f} → {offer['rates'][k]:.{places}f}"
                f" ({offer['rates'][k] - current[k]:+.{places}f})"
                for k, (label, unit, places) in RATE_FIELDS.items()
            ]
            if already_scheduled:
                lines.insert(0, "Tato revize je už uložená.")
            fixed_difference = sum(
                offer["rates"][k] - current[k] for k in ("breaker_monthly", "infrastructure_monthly")
            )
            variable = {
                mode: offer["rates"][f"distribution_{mode}"] - current[f"distribution_{mode}"]
                + sum(offer["rates"][k] - current[k] for k in ("system_services", "poze_kwh"))
                for mode in ("vt", "nt")
            }
            lines.append(f"- Rozdíl stálých poplatků: {fixed_difference:+.2f} Kč/měsíc.")
            lines.append(self._annual_effect(options, today, fixed_difference, variable))
            changes = "\n".join(lines)
        if can_restore:
            actions.append("restore")
            bare = {**values, **(fixed or {}).get("rates", {})}
            changes += "\n\nNávrat k vlastnímu ceníku obnoví: " + ", ".join(
                f"{label} {bare[k]:.{places}f} {unit}"
                for k, (label, unit, places) in RATE_FIELDS.items()
            )
        comparison = (dict(self._config_entry.options), key, values, current, tuple(actions))
        errors = {}
        if user_input is not None:
            action = user_input["action"]
            if comparison != self._regulatory_comparison or action not in actions:
                errors["base"] = "regulatory_preview_changed"
            else:
                return self._save_regulatory(
                    action, offer, key, operator, pending, active, existing, effective, now,
                )
        self._regulatory_comparison = comparison
        return self.async_show_form(
            step_id="regulatory_review",
            data_schema=vol.Schema({
                vol.Required("action"): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=actions, translation_key="regulatory_action")),
            }),
            description_placeholders={
                "start": period["valid_from"] if period else target.isoformat(),
                "profile": f"{DISTRIBUTORS[operator]} · {values['distribution_rate']}"
                           f" → {offer['rate'] if offer else values['distribution_rate']}"
                           f" · {values['breaker_phases']}×{values['breaker_amperes']} A",
                "changes": changes,
                "source": period["source"] if period else "https://eru.gov.cz/cenove-vymery",
                "common_source": period["common_source"] if period else "https://eru.gov.cz/cenove-vymery",
            },
            errors=errors,
        )

    def _save_regulatory(self, action, offer, key, operator, pending, active, existing, effective, now):
        """Sestaví jednu změnu options. Účinnost se vybírá podle času dodávky."""
        previous = dict(self._config_entry.options)
        options = {**previous}
        choices = dict(previous.get("regulatory_choices", {}))
        choices[key] = {"action": action}
        if action == "later":
            choices[key]["until"] = (now.astimezone(PRAGUE).date() + timedelta(days=7)).isoformat()
        options["regulatory_choices"] = choices
        options["regulatory_notice_operator"] = operator
        if action in ("apply", "apply_from_start", "restore"):
            events = [row for row in existing if row not in pending]
            billing = getattr(getattr(self._config_entry, "runtime_data", None), "billing", None)
            settlement = getattr(billing, "settlement", None)
            previous_revision = getattr(settlement, "_cost_revision", None)
            previous_identity = getattr(settlement, "_archive_source_identity", None)
            if action != "restore" or (active and active["rates"]):
                record = {**(active if action == "restore" else offer)}
                record.pop("previous_archive_revision", None)
                record.pop("previous_archive_identity", None)
                start = effective if action == "apply_from_start" else max(effective, now)
                if action == "restore":
                    start = now
                    record.update({"rates": {}, "id": "manual"})
                record["starts_at"] = start.isoformat()
                if previous_revision and previous_identity:
                    record.update({
                        "previous_archive_revision": previous_revision,
                        "previous_archive_identity": previous_identity,
                    })
                events.append(record)
            options.update({"regulatory_events": events, "distribution_operator": operator})
        # Roční překryv má vlastní časovou osu. Smluvní revize zde nepřepisujeme.
        return self.async_create_entry(title="", data=options)

    @staticmethod
    def _annual_effect(options, today, fixed, variable):
        """Použije pouze fakturu za 12 celých měsíců s měřenými součty VT i NT."""
        from .accounting_documents import bill_key, selected_ratio

        bills = json.loads(options.get("settled_bills", "[]"))
        for bill in sorted(bills, key=lambda row: row["end"], reverse=True):
            start, end = date.fromisoformat(bill["start"]), date.fromisoformat(bill["end"])
            if not (start.day == 1 and (end + timedelta(days=1)).day == 1 and end < today
                    and (end.year - start.year) * 12 + end.month - start.month == 11):
                continue
            ratio, _ = selected_ratio([bill], bill_key(bill), today)
            if ratio is None:
                continue
            nt = ratio * bill["energy_kwh"]
            vt = bill["energy_kwh"] - nt
            cost = fixed * 12 + vt * variable["vt"] + nt * variable["nt"]
            return (f"- Odhad za 12 měsíců: {cost:+.2f} Kč "
                    f"(doložený odběr za {start} až {end}, VT {vt:.1f} kWh, NT {nt:.1f} kWh).")
        return "- Roční odhad vyžaduje doložených 12 celých měsíců spotřeby zvlášť ve VT a NT."
