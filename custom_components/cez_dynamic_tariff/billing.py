"""Home Assistant adapter for full prices, forecasts and persisted estimates."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from itertools import pairwise

from homeassistant.components import persistent_notification
from homeassistant.core import callback
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store

from .accounting import CostLedger
from .band_pricing import BandPricing, instant
from .const import DOMAIN
from .pricing import (
    PROFILE_DEFAULTS,
    PROFILE_REVISION,
    PriceProfile,
    finite_number,
    parse_hdo_schedule,
    price_timeline,
    tariff_at,
)
from .regulatory import (
    PRAGUE,
    active_row,
    apply_rates,
    load_periods,
    offer_key,
    offer_period,
)
from .schedule import DEFAULT_SCHEDULES


class ElectricityBilling:
    """Read public entity states only; do not modify cez_hdo or energy settings."""

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self.values = {
            k: coordinator._option(k, v) for k, v in PROFILE_DEFAULTS.items()
        }
        self.profile = PriceProfile(self.values)
        self.strategy = BandPricing(
            {**coordinator.entry.data, **coordinator.entry.options}, PROFILE_DEFAULTS,
            coordinator._local_tz(), lambda day: coordinator._holidays is not None and day in coordinator._holidays,
            {k: [(r.start_minute, r.modifier_percent) for r in rows]
             for k, rows in DEFAULT_SCHEDULES.items()},
        )
        self._cancel_boundary = None
        self.store = Store(
            self.hass, 1, f"{DOMAIN}.billing_{coordinator.entry.entry_id}"
        )
        self.ledger = CostLedger()
        self.meter_gaps: list[tuple[datetime, datetime | None]] = []
        self.last_fixed = None
        self.last_pricing_refresh = None
        self._regulatory_periods = ()
        self._notice_sent = None
        self._notice_day = None
        self.timeline = []
        self.minimum = None
        self.status = "initializing"
        self.settlement = None
        if coordinator._option("accounting_enabled", False):
            from .settlement_history import SettlementHistory

            self.settlement = SettlementHistory(self)

    async def async_setup(self):
        """Restore totals, subscribe to source events and flush on unload."""
        saved = await self.store.async_load()
        self.ledger = CostLedger(saved)
        self._regulatory_periods = await self.hass.async_add_executor_job(load_periods)
        self._notice_sent = (saved or {}).get("regulatory_notice")
        # Rozpracovaný interval se obnoví pouze se všemi časovými hranicemi.
        # Delší výpadek dál označí CostLedger jako neoceněnou energii (>15 min).
        pending = (saved or {}).get("pending_sample")
        if (saved or {}).get("meter_source") == self.values["import_energy_entity"]:
            if pending:
                rows = [{**r, "start": instant(r["start"]), "end": instant(r["end"])}
                        for r in pending["rows"]]
                self.ledger.previous = (instant(pending["at"]), pending["energy"], rows, pending["minimum"])
            # Starší úložiště seznam nemá. Při změně elektroměru se mezery
            # původního zdroje nepřenášejí na nový zdroj.
            self.meter_gaps = [
                (instant(start), instant(end) if end else None)
                for start, end in (saved or {}).get("meter_gaps", [])
            ]
        if (saved or {}).get("last_fixed"):
            self.last_fixed = instant(saved["last_fixed"])
        if (saved or {}).get("last_pricing_refresh"):
            self.last_pricing_refresh = instant(saved["last_pricing_refresh"])
        if self.settlement is not None:
            await self.settlement.async_initialize()
        source_ids = [
            self.values[k]
            for k in (
                "hdo_entity",
                "hdo_schedule_entity",
                "hdo_valid_entity",
                "import_energy_entity",
            )
            if self.values[k]
        ]
        self.coordinator.entry.async_on_unload(
            async_track_state_change_event(self.hass, source_ids, self._source_changed)
        )

    @callback
    def _source_changed(self, event):
        """Capture each meter delta immediately, without coordinator debouncing."""
        if event.data["entity_id"] == self.values["import_energy_entity"]:
            state = event.data.get("new_state")
            energy = self._meter_value(state)
            self._sample_meter(event.time_fired, energy, self.coordinator._local_tz())
            self._save()
        self.hass.async_create_task(self.coordinator.async_request_refresh())

    def _sample_meter(self, when, energy, tz):
        """Eviduje ztracenou návaznost živých odečtů a předá vzorek účetnictví.

        Hranice jsou okamžiky v UTC, vstupní energie je v kWh. Opakovaný
        neplatný stav bez výchozího odečtu další mezeru neotevře. První platný
        vzorek ji uzavře a současně založí nový odečet pro další přírůstek.
        """
        if energy is None and self.ledger.previous is not None:
            self.meter_gaps.append((self.ledger.previous[0], None))
        elif energy is not None and self.meter_gaps and self.meter_gaps[-1][1] is None:
            start, _ = self.meter_gaps[-1]
            self.meter_gaps[-1] = (start, when)
        self.ledger.sample(when, energy, self.timeline, self.minimum, tz)

    @staticmethod
    def _meter_value(state):
        if state is None:
            return None
        factors = {"Wh": 0.001, "kWh": 1, "MWh": 1000}
        factor = factors.get(state.attributes.get("unit_of_measurement"))
        value = finite_number(state.state)
        if factor is None or value is None or value < 0:
            return None
        return value * factor

    @callback
    def _save(self):
        self.store.async_delay_save(self._saved_data, 10)

    def _saved_data(self):
        """Uloží cenu předchozího měření; reload nesmí zpětně změnit jeho cenu."""
        result = self.ledger.as_dict()
        result["meter_source"] = self.values["import_energy_entity"]
        result["regulatory_notice"] = self._notice_sent
        result["meter_gaps"] = [
            [start.isoformat(), end.isoformat() if end else None]
            for start, end in self.meter_gaps
        ]
        result["last_fixed"] = self.last_fixed.isoformat() if self.last_fixed else None
        result["last_pricing_refresh"] = self.last_pricing_refresh.isoformat() if self.last_pricing_refresh else None
        if self.ledger.previous:
            at, energy, rows, minimum = self.ledger.previous
            result["pending_sample"] = {"at": at.isoformat(), "energy": energy,
                "minimum": minimum, "rows": [{**r, "start": r["start"].isoformat(),
                "end": r["end"].isoformat()} for r in rows]}
        return result

    async def async_close(self):
        if self._cancel_boundary:
            self._cancel_boundary()
        if self.settlement is not None:
            await self.settlement.async_close()
        await self.store.async_save(self._saved_data())

    @callback
    def _boundary_changed(self, now):
        """Jednorázová obnova v přesném okamžiku ceny/aktivace; unload ji ruší."""
        self._cancel_boundary = None
        self.hass.async_create_task(self.coordinator.async_refresh())

    def _state(self, key):
        entity = self.values[key]
        return self.hass.states.get(entity) if entity else None

    def _notify_regulatory(self, utc, settings):
        """Jedna trvalá nabídka pro výměr a profil, se zapamatovaným odkladem.

        Volá se na startu a nejvýše jednou za český den. Na změnu profilu
        reaguje reload, který zachová již odeslané oznámení z úložiště.
        """
        today = utc.astimezone(PRAGUE).date()
        if self._notice_day == today:
            return
        self._notice_day = today
        first_year = min((int(row["valid_from"][:4]) for row in self._regulatory_periods),
                         default=today.year)
        if today.month != 12 and today.year < first_year:
            return
        target, period = offer_period(self._regulatory_periods, today)
        options = self.strategy.options
        profile = settings.get("fixed_profile") if settings["tariff_mode"] == "fixed_bands" else None
        values = profile or settings
        operator = "ČEZ" if profile else (
            options.get("regulatory_notice_operator")
            or settings.get("distribution_operator")
            or options.get("distribution_operator", "")
        )
        key = offer_key(period, values, operator, target)
        decision = options.get("regulatory_choices", {}).get(key, {})
        row = active_row(options, settings, utc, fixed=profile)
        approved = row and period and row["id"] == period["id"] and row["rates"]
        notification_id = f"{DOMAIN}_regulated_{self.coordinator.entry.entry_id}"
        action = decision.get("action")
        if approved or action in ("apply", "apply_from_start", "restore", "keep") or (
            action == "later" and today.isoformat() < decision["until"]
        ):
            persistent_notification.async_dismiss(self.hass, notification_id)
            return
        delivery = [key, decision.get("until")]
        if delivery == self._notice_sent:
            return
        if period:
            message = (
                f"Regulované ceny s platností od {period['valid_from']} jsou připravené. "
                "V nastavení integrace otevřete **Regulované ceny** a ověřte území, sazbu a jistič."
            )
        else:
            message = (
                f"Pro {target.year} chybí ověřený výměr. Dosavadní částky jsou provizorní. "
                "V nastavení integrace zkontrolujte **Regulované ceny** nebo zadejte vlastní ceník."
            )
        persistent_notification.async_create(
            self.hass, message, "ČEZ Dynamic Tariff · regulované ceny", notification_id,
        )
        self._notice_sent = delivery

    def calculate(self, now, modifier):
        """Return separate actual, baseline and simulated price series."""
        tz = self.coordinator._local_tz()
        now = now.astimezone(tz)
        utc = now.astimezone(UTC)
        settings = self.strategy.settings(utc)
        dynamic = settings["dynamic_pricing"]
        self._notify_regulatory(utc, settings)
        valid = self._state("hdo_valid_entity")
        live = self._state("hdo_entity")
        schedule = self._state("hdo_schedule_entity")
        intervals = []
        self.status = "hdo_unavailable"
        if (
            valid
            and valid.state == "on"
            and schedule
            and schedule.state not in ("unknown", "unavailable")
        ):
            try:
                updated = datetime.fromisoformat(schedule.attributes["last_update"])
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=tz)
                expires = updated.astimezone(UTC) + timedelta(days=6)
                if updated.astimezone(UTC) <= utc < expires:
                    intervals = parse_hdo_schedule(
                        schedule.attributes.get("schedule"), tz, expires
                    )
                    self.status = "ok" if intervals else "invalid_hdo_schedule"
                else:
                    self.status = "expired_hdo_schedule"
            except (KeyError, TypeError, ValueError):
                self.status = "invalid_hdo_schedule"
        live_tariff = (
            ("NT" if live.state == "on" else "VT")
            if live and live.state in ("on", "off") and valid and valid.state == "on"
            else None
        )
        if intervals and live_tariff != tariff_at(intervals, utc):
            intervals = []
            self.status = "hdo_state_schedule_mismatch"
        if self.status in ("expired_hdo_schedule", "hdo_state_schedule_mismatch"):
            live_tariff = None
        start = datetime.combine(now.date(), time.min, tzinfo=tz)
        end = datetime.combine(now.date() + timedelta(days=2), time.min, tzinfo=tz)
        self.timeline = price_timeline(
            start,
            end,
            intervals,
            self.profile,
            lambda when: (
                self.coordinator._current_window(when.astimezone(tz)).modifier_percent
            ),
            None,
            self.strategy,
        )
        future = [r for r in self.timeline if r["end"] > utc]
        complete = bool(future) and all(r["price_kwh"] is not None for r in future)
        known = [r for r in future if r["price_kwh"] is not None]
        best = min(known, key=lambda r: r["price_kwh"]) if complete else None
        self.minimum = best["price_kwh"] if best else None
        quote = self.strategy.quote(utc, live_tariff, modifier, dynamic)
        current, baseline, simulated = (quote[k] for k in (
            "price_kwh", "without_dynamic_kwh", "with_dynamic_kwh"))
        if quote["strategy_status"] != "ok" and (
            quote["strategy_status"] != "trial_weight_missing" or dynamic
        ):
            self.status = quote["strategy_status"]
        if self._cancel_boundary:
            self._cancel_boundary()
        # Půlnoc obnoví denní účetnictví i při stejné ceně po celé dva dny.
        midnight = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
        next_edge = min([midnight, *(r["end"] for r in self.timeline if r["end"] > utc)])
        if next_edge is not None:
            self._cancel_boundary = async_track_point_in_utc_time(self.hass, self._boundary_changed, next_edge)
        # Preserve observed past prices, and replace only the future of the
        # active meter interval. Unknown periods remain visible as unpriced kWh.
        if self.ledger.previous is not None:
            observed_at, previous_energy, previous_rows, previous_best = (
                self.ledger.previous
            )
            # Aktivace platí od uloženého okamžiku, nikoli až od dokončení
            # reloadu. Již pozorované ceny před touto hranicí zůstávají původní.
            seen = self.last_pricing_refresh or observed_at
            cutoff = min([utc, *self.strategy.edges(seen - timedelta(microseconds=1), utc)])
            past = [
                {**row, "end": min(row["end"], cutoff)}
                for row in previous_rows
                if row["start"] < cutoff and row["end"] > observed_at
            ]
            upcoming = [
                {**row, "start": max(row["start"], cutoff)}
                for row in self.timeline
                if row["end"] > cutoff
            ]
            self.ledger.previous = (
                observed_at,
                previous_energy,
                past + upcoming,
                previous_best,
            )
        self.last_pricing_refresh = utc
        energy = self._meter_value(self._state("import_energy_entity"))
        if self.ledger.previous is None:
            self._sample_meter(utc, energy, tz)
        if self.last_fixed is not None and utc > self.last_fixed:
            edges = sorted({self.last_fixed, utc, *self.strategy.edges(self.last_fixed, utc)})
            for left, right in pairwise(edges):
                selected = self.strategy.settings(left)["dynamic_pricing"]
                for key, variant in (("fixed_cost", selected), ("without_fixed_cost", False),
                                     ("dynamic_fixed_cost", True)):
                    monthly = self.strategy.monthly(left, variant)
                    if monthly is not None:
                        self.ledger.accrue_fixed(left, right, monthly, tz, key)
        self.last_fixed = utc
        self._save()
        totals = self.ledger.totals
        today = self.ledger.days.get(now.date().isoformat(), {})
        day_end = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC)
        day_start = start.astimezone(UTC)
        # Evidence slouží dennímu přehledu. Uzavřené mezery odložíme po
        # místní půlnoci; otevřená zůstane i přes půlnoc a restart.
        self.meter_gaps = [
            (left, right) for left, right in self.meter_gaps
            if right is None or right > day_start
        ]
        daily_meter_gaps = [
            {"start": left.isoformat(), "end": right.isoformat() if right else None}
            for left, right in self.meter_gaps if left < day_end
        ]
        daily_fixed = self.strategy.daily_fee(day_start, day_end, None)
        baseline_daily = self.strategy.daily_fee(day_start, day_end, False)
        monthly = self.strategy.monthly(utc, dynamic)
        active_profile = settings.get("fixed_profile") if settings["tariff_mode"] == "fixed_bands" else None
        # Roční odběr z pevného importu patří k jeho POZE a odhadu stálé kWh;
        # standardní referenční profil si ponechá svůj dosavadní odhad.
        annual = active_profile.get("annual_import_kwh", settings["annual_import_kwh"]) if dynamic and active_profile else settings["annual_import_kwh"]
        allocation = monthly * 12 / annual if monthly is not None and annual > 0 else None
        include_fixed = self.values["include_standing_fees"]
        meter_configured = bool(self.values["import_energy_entity"])
        comparison_complete = not totals["comparison_unpriced_kwh"] and not totals["unpriced_kwh"] and quote["strategy_status"] == "ok"
        display_rates = {k: settings.get(k, v) for k, v in PROFILE_DEFAULTS.items()}
        if active_profile:
            display_rates.update(active_profile["rates"])
            for key in ("distribution_rate", "breaker_amperes", "breaker_phases", "annual_import_kwh"):
                display_rates[key] = active_profile.get(key, display_rates[key])
            display_rates = apply_rates(self.strategy.options, display_rates, utc, fixed=active_profile)
        result = {
            "total_price": current,
            "price_without_dynamic": baseline,
            "price_with_dynamic": simulated,
            "active_trade_price": quote["trade_price"],
            "active_price_level": quote["price_level"] if current is not None and simulated is not None else None,
            "active_tariff_mode": quote["tariff_mode"],
            "allocated_price": (current + allocation)
            if current is not None and allocation is not None
            else None,
            "monthly_fixed_cost": monthly,
            "daily_fixed_cost": daily_fixed,
            "daily_cost": today.get("actual_cost", 0)
            + (daily_fixed if include_fixed else 0)
            if meter_configured and (not include_fixed or daily_fixed is not None)
            else None,
            "daily_savings": today.get("without_cost", 0) - today.get("actual_cost", 0)
            + (baseline_daily - daily_fixed if include_fixed else 0)
            if meter_configured and comparison_complete and (not include_fixed or daily_fixed is not None)
            else None,
            "minimum_price": self.minimum,
            "best_price_start": max(best["start"], utc) if best else None,
            "next_price_change": next(
                (
                    r["start"]
                    for r in future
                    if r["start"] > utc
                    and r["price_kwh"] is not None
                    and current is not None
                    and abs(r["price_kwh"] - current) > 1e-9
                ),
                None,
            )
            if complete
            else None,
            "price_forecast": "complete" if complete else "incomplete",
            "actual_cost": totals["actual_cost"] if meter_configured else None,
            "total_cost": totals["actual_cost"]
            + (totals["fixed_cost"] if include_fixed else 0)
            if meter_configured
            else None,
            "dynamic_savings": totals["without_cost"] - totals["dynamic_cost"]
            + (totals["without_fixed_cost"] - totals["dynamic_fixed_cost"] if include_fixed else 0)
            if meter_configured and comparison_complete
            else None,
            "realized_savings": totals["without_cost"] - totals["actual_cost"]
            + (totals["without_fixed_cost"] - totals["fixed_cost"] if include_fixed else 0)
            if meter_configured and comparison_complete
            else None,
            "potential_savings": totals["potential_savings"]
            if meter_configured
            else None,
            "unpriced_energy": totals["unpriced_kwh"] if meter_configured else None,
            "daily_meter_gaps": daily_meter_gaps,
            "metadata": {
                **quote,
                "hdo_tariff": live_tariff,
                "planned_activations": [{"starts_at": e["starts_at"], "mode": e["settings"]["tariff_mode"]}
                    for e in self.strategy.options.get("pricing_events", []) if instant(e["starts_at"]) > utc],
                "comparison_reference": "standard_profile_without_dynamic",
                "allocation_annual_import_kwh": annual,
                "comparison_complete": comparison_complete,
                "comparison_unpriced_kwh": totals["comparison_unpriced_kwh"],
                "savings_status": "model_not_confirmed_cez_refund",
                "pricing_status": self.status,
                "dynamic_pricing": dynamic,
                "include_standing_fees": include_fixed,
                "day": now.date().isoformat(),
                "daily_variable_cost": today.get("actual_cost", 0),
                "daily_standing_fee": daily_fixed,
                "daily_cost_method": "measured_import_plus_full_calendar_day_fee",
                "distribution_rate": display_rates["distribution_rate"],
                "breaker_amperes": display_rates["breaker_amperes"],
                "breaker_phases": display_rates["breaker_phases"],
                "vat_included": True,
                "price_list": active_profile or {
                    key.removeprefix("price_list_"): self.coordinator._option(key, None)
                    for key in (
                        "price_list_source",
                        "price_list_sha256",
                        "price_list_trade_effective",
                        "price_list_distribution_effective",
                        "price_list_imported_at",
                        "price_list_poze_estimated",
                        "price_list_rates_edited",
                    )
                },
                "profile_revision": PROFILE_REVISION
                if all(
                    self.values[k] == v
                    for k, v in PROFILE_DEFAULTS.items()
                    if isinstance(v, float) and k != "annual_import_kwh"
                )
                and all(
                    self.values[k] == PROFILE_DEFAULTS[k]
                    for k in ("distribution_rate", "breaker_amperes", "breaker_phases")
                )
                else "custom",
                "rates": display_rates,
                "standard_rates": {k: settings.get(k, v) for k, v in PROFILE_DEFAULTS.items()},
                "monitored_energy_kwh": totals["energy_kwh"],
                "unpriced_energy_kwh": totals["unpriced_kwh"],
                "accounting_method": "meter_deltas_uniform_within_15_minutes",
                "potential_method": "all_import_shifted_to_best_known_price_before_end_of_tomorrow",
                "hdo_entity": self.values["hdo_entity"],
                "forecast_complete": complete,
            },
            "forecast": [
                {**r, "start": r["start"].isoformat(), "end": r["end"].isoformat()}
                for r in self.timeline
            ],
        }
        return result
