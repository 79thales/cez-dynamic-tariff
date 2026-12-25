"""Read existing HA/EDC statistics and fill only missing electricity costs."""

from __future__ import annotations

import json
import logging
from bisect import bisect_right
from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta

import holidays
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.components.recorder.statistics import (
    get_metadata,
    statistics_during_period,
)

from .accounting import CostLedger
from .accounting_archive import fingerprint
from .accounting_documents import estimate_gaps, selected_ratio
from .accounting_insights import closed_days, monthly_reports, price_sample
from .accounting_recovery import AccountingRecovery
from .const import DOMAIN
from .edc_source import income_statistic_id
from .historical_hdo import (
    HDO_LOOKBACK,
    bounds,
    holes,
    index_schedules,
    infer_schedule,
    reconcile,
)
from .pricing import (
    HdoInterval,
    PriceProfile,
    finite_number,
    parse_hdo_schedule,
    price_timeline,
)
from .settlement import (
    SETTLEMENT_DEFAULTS,
    advance_paid_amount,
    advances,
    consumption_profile,
    period_advances,
    remaining_import,
    standing_fees,
)

_LOGGER = logging.getLogger(__name__)


class SettlementHistory(AccountingRecovery):
    """No statistics imports, no new energy meters, no writes to other integrations."""

    def __init__(self, billing):
        self.billing = billing
        self.coordinator = billing.coordinator
        self.hass = billing.hass
        self.values = {
            k: self.coordinator._option(k, v) for k, v in SETTLEMENT_DEFAULTS.items()
        }
        self.result = {}
        self.last_read = None
        self.raw = None
        self._init_recovery()

    @property
    def trial(self):
        return self.values["dynamic_contract_mode"] == "trial"

    @property
    def meter_id(self):
        return getattr(self, "_resolved_meter", None) or (
            self.values["accounting_energy_entity"]
            or self.billing.values["import_energy_entity"]
        )

    @property
    def contract_known(self):
        return (
            not self.billing.values["dynamic_pricing"]
            or self.values["dynamic_contract_mode"] != "unknown"
        )

    def _revenue_id(self):
        entity = self.values["shared_income_entity"]
        state = self.hass.states.get(entity) if entity else None
        # EDC exposes its existing financial Energy statistic. Prefer it over
        # multiplying shared kWh or summing receiver entities a second time.
        return income_statistic_id(state, entity)

    def _read(self, now, start, revenue_id, *, scan_end=None):
        meter = self.meter_id
        own_ids = getattr(self, "_financial_ids", {})
        cost = getattr(self, "_resolved_cost", None) or self.values["historical_cost_entity"] or own_ids.get("actual_cost", f"sensor.{DOMAIN}_actual_cost")
        ids = {meter, cost}
        unpriced_id = own_ids.get("unpriced_energy", f"sensor.{DOMAIN}_unpriced_energy")
        savings_id = own_ids.get("realized_savings", f"sensor.{DOMAIN}_realized_savings")
        if not self.values["historical_cost_entity"]:
            ids.add(unpriced_id)
            ids.add(savings_id)
        if revenue_id:
            ids.add(revenue_id)
        metadata = get_metadata(self.hass, statistic_ids=ids)
        valid_ids = {k for k, (_, meta) in metadata.items() if meta.get("has_sum")}
        # Never consume a monetary statistic as energy, or multiply an already
        # monetary EDC statistic by the selling price.
        units = {k: meta[1].get("unit_of_measurement") for k, meta in metadata.items()}
        reuse_default = meter == getattr(self, "_billing_meter", self.billing.values["import_energy_entity"])
        if not reuse_default and not self.values["historical_cost_entity"]:
            valid_ids.difference_update({cost, savings_id, unpriced_id})
        if units.get(meter) not in ("Wh", "kWh", "MWh"):
            valid_ids.discard(meter)
        if units.get(unpriced_id) not in ("Wh", "kWh", "MWh"):
            valid_ids.discard(unpriced_id)
        for monetary in (cost, revenue_id, savings_id):
            if units.get(monetary) != "CZK":
                valid_ids.discard(monetary)
        horizon = start if scan_end else min(start, now - timedelta(days=730))
        closed_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
        read_end = min(scan_end, closed_hour) if scan_end else closed_hour
        hourly = (
            statistics_during_period(
                self.hass,
                horizon,
                read_end,
                valid_ids,
                "hour",
                {"energy": "kWh"},
                {"change"},
            )
            if valid_ids and horizon < read_end
            else {}
        )
        # State history is used only for today's uncompiled tail and public HDO
        # schedules. Long-term energy deltas are already calculated by Recorder.
        midnight = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
        short_today = (
            statistics_during_period(
                self.hass,
                midnight,
                closed_hour + timedelta(hours=1),
                valid_ids,
                "5minute",
                {"energy": "kWh"},
                {"change", "state"},
            )
            if valid_ids and scan_end is None
            else {}
        )
        entities = [meter]
        if reuse_default or self.values["historical_cost_entity"]:
            entities.append(cost)
        if reuse_default and not self.values["historical_cost_entity"]:
            entities.append(savings_id)
        history = get_significant_states(
            self.hass,
            midnight - timedelta(minutes=15),
            now,
            entity_ids=[e for e in entities if e],
            significant_changes_only=False,
            minimal_response=False,
        ) if scan_end is None else {}
        reasons = []
        if meter not in valid_ids:
            reasons.append("energy_metadata_missing" if meter not in metadata else "energy_unit_invalid" if units.get(meter) not in ("Wh", "kWh", "MWh") else "energy_statistic_has_no_sum")
        if revenue_id and revenue_id not in valid_ids:
            reasons.append("income_metadata_invalid")
        schedule_id = getattr(self, "_resolved_schedule", self.billing.values["hdo_schedule_entity"])
        if schedule_id:
            try:
                history.update(
                    get_significant_states(
                        self.hass,
                        (start if scan_end else max(start, now - timedelta(days=14))) - HDO_LOOKBACK,
                        scan_end or now,
                        entity_ids=[schedule_id],
                        significant_changes_only=False,
                        minimal_response=False,
                    )
                )
                if self._hdo_read_failed:
                    _LOGGER.info("Historical HDO recovered entity=%s", schedule_id)
                self._hdo_read_failed = False
            except Exception:
                # Výpadek historie HDO nesmí zahodit nezávislé energie.
                if not self._hdo_read_failed:
                    _LOGGER.exception("Cannot read historical HDO entity=%s", schedule_id)
                self._hdo_read_failed = True
                reasons.append("hdo_history_unavailable")
        return {
            "hourly": hourly,
            "history": history,
            "cost_id": cost,
            "revenue_id": revenue_id,
            "closed_hour": closed_hour,
            "midnight": midnight,
            "units": units,
            "unpriced_id": unpriced_id,
            "savings_id": savings_id,
            "short_today": short_today,
            "reason_codes": reasons,
            "requested_start": horizon.timestamp(),
            "requested_end": read_end.timestamp(),
        }

    def _intervals(self, now):
        schedule_id = getattr(self, "_resolved_schedule", self.billing.values["hdo_schedule_entity"])
        states = list(self.raw["history"].get(schedule_id, []))
        live = self.hass.states.get(schedule_id)
        if live:
            states.append(live)
        schedules = []
        source = getattr(self, "_hdo_identity", None)
        if source:
            for stamp, rows in self.archive.data["schedules"].get(source, {}).items():
                schedules.append((datetime.fromtimestamp(float(stamp), UTC), [
                    HdoInterval(datetime.fromtimestamp(r["start"], UTC), datetime.fromtimestamp(r["end"], UTC), r["tariff"])
                    for r in rows
                ]))
        for state in states:
            try:
                updated = datetime.fromisoformat(state.attributes["last_update"])
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=now.tzinfo)
                rows = parse_hdo_schedule(
                    state.attributes.get("schedule"),
                    now.tzinfo,
                    updated + timedelta(days=6),
                )
                if rows:
                    if source and not self.archive.save_schedule(source, updated, rows):
                        self._reasons.add("hdo_schedule_conflict")
                        continue
                    if source:
                        # Použij celé sjednocené pokrytí archivu, ne poslední
                        # zkrácený denní výřez stejné revize ze zdroje HDO.
                        rows = [
                            HdoInterval(
                                datetime.fromtimestamp(r["start"], UTC),
                                datetime.fromtimestamp(r["end"], UTC),
                                r["tariff"],
                            )
                            for r in self.archive.data["schedules"][source][str(updated.timestamp())]
                        ]
                    schedules.append((updated, rows))
                else:
                    self._reasons.add("hdo_schedule_invalid")
            except (KeyError, ValueError, TypeError):
                self._reasons.add("hdo_schedule_invalid")
                continue
        # Each day gets the newest public schedule which actually covers it.
        return sorted({s[0].timestamp(): s for s in schedules}.values(), key=lambda item: item[0], reverse=True)

    def _historical_day(self, day, schedules, now, cache):
        # Indexujeme původní rozvrhy jednou za dávku. Cena a výsledek
        # odvození se sdílí po místních dnech mezi všemi hodinami.
        if "hdo_days" not in cache:
            cache["hdo_days"] = index_schedules(schedules, now.tzinfo)
            cache["hdo_holidays"] = holidays.country_holidays("CZ")
            owners = self.archive.data["schedules"]
            cache["hdo_other_days"] = {
                datetime.fromtimestamp(row["start"], now.tzinfo).date()
                for owner, revisions in owners.items()
                if owner != getattr(self, "_hdo_identity", None)
                for rows in revisions.values()
                for row in rows
            }
        days = cache["hdo_days"]
        known, conflict = reconcile(days.get(day, ()))
        left, right = bounds(day, now.tzinfo)
        inferred = []
        report = None
        if day < now.date() and holes(known, left, right):
            inferred, report = infer_schedule(
                day, now.tzinfo, days, known, cache["hdo_holidays"].__contains__,
                source_ok=bool(getattr(self, "_hdo_identity", None))
                and "hdo_schedule_conflict" not in self._reasons
                and "hdo_source_missing" not in getattr(self, "_source_warnings", ())
                and "hdo_source_disabled" not in getattr(self, "_source_warnings", ()),
                target_conflict=conflict,
                other_days=cache["hdo_other_days"],
            )
        # Otisk celé ověřené části zahrnuje i rozšíření téže revize
        # po půlnoci. Platná cena se běžně přečte bez minutového přepočtu.
        signature = fingerprint([
            (row.start.timestamp(), row.end.timestamp(), row.tariff) for row in known
        ]) if known else None
        return known, inferred, report, signature

    def _hour_cost(self, row, monetary, schedules, now, timeline_cache):
        """Cena jedné uzavřené hodiny: finance → historická cena → archiv.

        Energie je kWh, výstup Kč a neoceněné kWh. Archiv obsahuje jen
        kompletní hodiny, nula odběru je kompletní i bez HDO. Revidované
        finance nahrazují stejný klíč; jiná energie nepoužije starou cenu.
        """
        energy, stamp = row["change"], row["start"]
        revision = getattr(self, "_cost_revision", None)
        if monetary is not None and monetary >= 0 and (energy > 0 or monetary == 0):
            if revision:
                self.archive.save_cost(revision, stamp, energy, monetary, "monetary_statistic")
            return monetary, 0.0
        old = self.archive.cost(revision, stamp, energy) if revision else None
        if old is None and revision:
            from .band_pricing import previous_archive_revision

            archived = previous_archive_revision(self.billing.strategy.options,
                datetime.fromtimestamp(stamp, UTC), datetime.fromtimestamp(stamp + 3600, UTC),
                getattr(self, "_archive_source_identity", None))
            if archived:
                old = self.archive.cost(archived, stamp, energy)
                if old is not None:
                    # Převzetí ověřené starší hodiny je idempotentní. Původní
                    # archiv zůstává uložený a nové pokrytí vidí shodný výsledek.
                    original = self.archive.data["costs"][archived][str(int(stamp))]
                    self.archive.save_cost(revision, stamp, energy, old, original["source"])
                    self.archive.data["costs"][revision][str(int(stamp))].update(original)
        when = datetime.fromtimestamp(stamp, now.tzinfo)
        if self._profile_at(when.date()) is None and old is None and energy > 0:
            self._reasons.add("historical_price_missing")
        # Ověřené finance nelze zhoršit chybějícím rozvrhem. Historické HDO
        # se při novém platném rozvrhu přepočítá; timeline sdílíme za celý den.
        old_row = self.archive.data["costs"].get(revision, {}).get(str(int(stamp)), {})
        if old is not None and old_row.get("source") == "monetary_statistic":
            return old, 0.0
        if when.date() not in timeline_cache:
            timeline_cache[when.date()] = self._historical_day(
                when.date(), schedules, now, timeline_cache
            )
        known, inferred, report, signature = timeline_cache[when.date()]
        if old is not None and signature and old_row.get("hdo_signature") == signature:
            return old, 0.0
        price_key = ("hdo_prices", when.date())
        if price_key not in timeline_cache:
            exact = self._timeline(when.date(), schedules, now, intervals=known)
            estimate = self._timeline(when.date(), schedules, now, intervals=inferred) if inferred else []
            if inferred and not estimate:
                report = {**report, "reason": "target_pricing_unavailable"}
            timeline_cache[price_key] = exact, estimate, report
        exact, estimate, report = timeline_cache[price_key]
        left = when.astimezone(UTC)
        right = left + timedelta(hours=1)

        def price_hour(timeline):
            # Recorder poskytuje kWh za skutečnou hodinu. Při dělení
            # používáme stávající poměr překrytých sekund k 3600.
            cost, seconds = 0.0, 0.0
            for price in timeline:
                overlap = max(0, (min(right, price["end"]) - max(left, price["start"])).total_seconds())
                if price["price_kwh"] is not None:
                    cost += energy * overlap / 3600 * price["price_kwh"]
                    seconds += overlap
            return cost, seconds

        variable, seconds = price_hour(exact)
        if seconds >= 3600 or energy == 0:
            if revision:
                self.archive.save_cost(revision, stamp, energy, variable, "historical_hdo")
                self.archive.data["costs"][revision][str(int(stamp))]["hdo_signature"] = signature
            return variable, 0.0
        if old is not None:
            return old, 0.0
        # Odhad zůstává mimo archiv potvrzených cen. Po restartu se
        # obnoví ze stejných původních rozvrhů a ustoupí nové skutečnosti.
        if report is not None:
            estimated_cost, estimated_seconds = price_hour(estimate)
            estimated_kwh = energy * estimated_seconds / 3600
            timeline_cache.setdefault("hdo_estimates", {})[stamp] = (
                report, estimated_cost, estimated_kwh
            )
            seconds += estimated_seconds
        return variable, energy * max(0, 1 - seconds / 3600)

    def _profile_at(self, day):
        # Nové revize se zpětně vybírají podle času. Stálá platba za den
        # respektuje i aktivaci uprostřed dne, cena kWh má přesné hranice níže.
        if self._strategy_for_day(day):
            left = datetime.combine(day, time.min, tzinfo=self.coordinator._local_tz()).astimezone(UTC)
            right = datetime.combine(day + timedelta(days=1), time.min, tzinfo=self.coordinator._local_tz()).astimezone(UTC)
            fee = self.billing.strategy.daily_fee(left, right, False if self.trial else None)
            if fee is None:
                return None
            return PriceProfile({
                **self.billing.strategy.settings(left),
                "_monthly_override": fee * monthrange(day.year, day.month)[1],
            })
        calculator = getattr(self, "_calculation_coordinator", self.coordinator)
        current = self.values["current_price_start"] or calculator._option(
            "price_list_trade_effective", ""
        )
        if current and day >= date.fromisoformat(current):
            return self.billing.profile
        for row in sorted(
            json.loads(self.values["historical_profiles"]),
            key=lambda r: r["start"],
            reverse=True,
        ):
            if (
                date.fromisoformat(row["start"])
                <= day
                <= date.fromisoformat(row["end"])
            ):
                return PriceProfile({**self.billing.values, **row["rates"]})
        return None

    def _strategy_for_day(self, day):
        """Historický ceník před první revizí má svoji vlastní platnost."""
        from .band_pricing import instant
        from .regulatory import regulation_edges

        strategy = self.billing.strategy
        tz = self.coordinator._local_tz()
        if any(instant(row["starts_at"]).astimezone(tz).date() <= day
               for row in strategy.options.get("pricing_events", ())):
            return True
        # Samotný výměr dosvědčuje regulované poplatky. Pro ocenění starších
        # dnů potřebujeme i datum platnosti zadané obchodní ceny.
        calculator = getattr(self, "_calculation_coordinator", self.coordinator)
        current = self.values["current_price_start"] or calculator._option("price_list_trade_effective", "")
        return bool(current and date.fromisoformat(current) <= day and any(
            edge.astimezone(tz).date() <= day for edge in regulation_edges(strategy.options)
        ))

    def _timeline(self, day, schedules, now, *, intervals=None):
        left = datetime.combine(day, time.min, tzinfo=now.tzinfo)
        right = left + timedelta(days=1)
        profile = self._profile_at(day)
        if intervals is None:
            intervals = next(
                (
                    rows
                    for _, rows in schedules
                    if any(r.start <= left.astimezone(UTC) < r.end for r in rows)
                ),
                [],
            )
        dynamic_start = self.values["dynamic_start"]
        mode_known = (
            not self.billing.values["dynamic_pricing"]
            or bool(dynamic_start)
            or day == now.date()
        )
        dynamic = (
            self.billing.values["dynamic_pricing"]
            and (not dynamic_start or day >= date.fromisoformat(dynamic_start))
            and not self.trial
        )
        if profile is None or not mode_known or not intervals:
            return []
        if not self.contract_known and dynamic:
            return []
        if day == now.date() and self.billing.status != "ok":
            return []
        strategy = self.billing.strategy if self._strategy_for_day(day) else None
        # Historická revize obsahuje vlastní volbu skutečné dynamické ceny.
        # Smluvní trial nebo období před jejím začátkem ji stále potlačí.
        selected = None if strategy and not self.trial and (
            not dynamic_start or day >= date.fromisoformat(dynamic_start)) else dynamic
        return price_timeline(
            left,
            right,
            intervals,
            profile,
            lambda when: (
                getattr(self, "_calculation_coordinator", self.coordinator)._current_window(
                    when.astimezone(now.tzinfo)
                ).modifier_percent
            ),
            selected,
            strategy,
        )

    def _known_costs(self, left, right, costs, times, savings, saving_times):
        """Look up already calculated monetary increments before pricing anything."""
        if not self.contract_known and not self.values["historical_cost_entity"]:
            return None

        def pair(states, stamps):
            i = bisect_right(stamps, left + timedelta(seconds=2)) - 1
            j = bisect_right(stamps, right + timedelta(seconds=2)) - 1
            if i < 0 or j < 0 or i == j:
                return None
            a, b = states[i], states[j]
            if (
                abs((a.last_updated - left).total_seconds()) > 2
                or abs((b.last_updated - right).total_seconds()) > 2
            ):
                return None
            before, after = finite_number(a.state), finite_number(b.state)
            return after - before if before is not None and after is not None else None

        actual = pair(costs, times)
        if actual is None or actual < 0:
            return None
        saved = (
            pair(savings, saving_times)
            if not self.values["historical_cost_entity"]
            else None
        )
        baseline = actual + saved if saved is not None else None
        if self.trial and not self.values["historical_cost_entity"]:
            if baseline is None or baseline < 0:
                return None
            actual = baseline
        result = {"actual_cost": actual}
        if baseline is not None and baseline >= 0:
            result["without_cost"] = baseline
        return result

    def _today(self, now, schedules):
        """Reuse monetary readings where present; reconstruct earlier intervals.

        Replaying source samples into the same CostLedger preserves the existing
        15-minute gap, reset, DST and uniform-interval rules. Only missing costs
        are valued; this ledger is ephemeral and never added to live totals.
        """
        if self.raw.get("short_today", {}).get(self.meter_id):
            return self._today_statistics(now, schedules)
        midnight = self.raw["midnight"]
        meter_id = self.meter_id
        meter_states = list(self.raw["history"].get(meter_id, []))
        live = self.hass.states.get(meter_id)
        if live:
            meter_states.append(live)
        meter_states = sorted(
            {s.last_updated: s for s in meter_states}.values(),
            key=lambda s: s.last_updated,
        )
        before = [s for s in meter_states if s.last_updated <= midnight]
        selected = (before[-1:] if before else []) + [
            s for s in meter_states if s.last_updated > midnight
        ]
        costs = sorted(
            self.raw["history"].get(self.raw["cost_id"], []),
            key=lambda s: s.last_updated,
        )
        cost_times = [s.last_updated for s in costs]
        savings = sorted(
            self.raw["history"].get(self.raw.get("savings_id", ""), []),
            key=lambda s: s.last_updated,
        )
        saving_times = [s.last_updated for s in savings]
        ledger = CostLedger()
        timeline = self._timeline(now.date(), schedules, now)
        covered = bool(selected) and selected[0].last_updated <= midnight
        boundary_value = None
        if len(selected) > 1 and selected[0].last_updated < midnight:
            left, right = selected[:2]
            a, b = self.billing._meter_value(left), self.billing._meter_value(right)
            seconds = (right.last_updated - left.last_updated).total_seconds()
            if a is not None and b is not None and b >= a and 0 < seconds <= 900:
                boundary_value = (
                    a
                    + (b - a) * (midnight - left.last_updated).total_seconds() / seconds
                )
            else:
                covered = False
        previous_state = None
        gaps = []
        reused = 0
        baseline_known = True
        for state in selected:
            when = (
                max(state.last_updated, midnight)
                if previous_state is None
                else state.last_updated
            )
            value = self.billing._meter_value(state)
            if previous_state is None and boundary_value is not None:
                value = boundary_value
            if value is None:
                covered = False
            known_costs = None
            if previous_state is not None:
                left = previous_state.last_updated
                previous_value = self.billing._meter_value(previous_state)
                if (state.last_updated - left).total_seconds() > 900 or (
                    value is not None
                    and previous_value is not None
                    and value < previous_value
                ):
                    covered = False
                if left >= midnight:
                    known_costs = self._known_costs(
                        left,
                        state.last_updated,
                        costs,
                        cost_times,
                        savings,
                        saving_times,
                    )
                    if (
                        value == previous_value
                        and known_costs
                        and known_costs["actual_cost"] != 0
                    ):
                        known_costs = None
                if known_costs is not None:
                    reused += 1
                    baseline_known = baseline_known and "without_cost" in known_costs
            unpriced_before = ledger.totals["unpriced_kwh"]
            ledger.sample(when, value, timeline, tz=now.tzinfo, known_costs=known_costs)
            unpriced_delta = ledger.totals["unpriced_kwh"] - unpriced_before
            if unpriced_delta > 1e-6 and previous_state is not None:
                gaps.append({"start": max(previous_state.last_updated, midnight),
                             "end": when, "kwh": unpriced_delta})
            previous_state = state
        if not selected or (now - selected[-1].last_updated).total_seconds() > 900:
            covered = False
        totals = ledger.totals
        totals["baseline_known"] = baseline_known
        totals["unpriced_intervals"] = gaps
        totals["energy_complete"] = covered
        totals["through"] = selected[-1].last_updated.isoformat() if selected else None
        complete = covered and totals["unpriced_kwh"] < 1e-6
        return totals, complete, reused

    def _today_statistics(self, now, schedules):
        """Reuse existing five-minute increments, including valid zero import."""
        stats = self.raw["short_today"]
        rows = sorted(stats[self.meter_id], key=lambda r: r["start"])
        costs = {
            r["start"]: r.get("change") for r in stats.get(self.raw["cost_id"], [])
        }
        savings = {
            r["start"]: r.get("change") for r in stats.get(self.raw["savings_id"], [])
        }
        unpriced = {
            r["start"]: r.get("change") for r in stats.get(self.raw["unpriced_id"], [])
        }
        if costs and not self.values["historical_cost_entity"]:
            costs.pop(min(costs))
        if not self.contract_known and not self.values["historical_cost_entity"]:
            costs.clear()
        midnight = self.raw["midnight"].astimezone(UTC)
        ledger = CostLedger()
        energy = 0.0
        timeline = self._timeline(now.date(), schedules, now)
        ledger.sample(midnight, energy, timeline, tz=now.tzinfo)
        cursor, complete, reused, baseline_known = midnight, True, 0, True
        gaps = []
        for row in rows:
            left = datetime.fromtimestamp(row["start"], UTC)
            right = datetime.fromtimestamp(row.get("end", row["start"] + 300), UTC)
            if right > now or left < midnight:
                continue
            amount = row.get("change")
            if (
                left != cursor
                or amount is None
                or amount < 0
                or ("state" in row and row["state"] is None)
            ):
                complete = False
                continue
            known = None
            cost = costs.get(row["start"])
            if (
                cost is not None
                and cost >= 0
                and (
                    self.values["historical_cost_entity"]
                    or unpriced.get(row["start"]) == 0
                )
            ):
                saved = savings.get(row["start"])
                baseline = cost + saved if saved is not None else None
                if self.trial and not self.values["historical_cost_entity"]:
                    cost = baseline
                if cost is not None and cost >= 0:
                    known = {"actual_cost": cost}
                    if baseline is not None:
                        known["without_cost"] = baseline
                    baseline_known = baseline_known and baseline is not None
                    reused += 1
            energy += amount
            unpriced_before = ledger.totals["unpriced_kwh"]
            ledger.sample(right, energy, timeline, tz=now.tzinfo, known_costs=known)
            unpriced_delta = ledger.totals["unpriced_kwh"] - unpriced_before
            if unpriced_delta > 1e-6:
                gaps.append({"start": left, "end": right, "kwh": unpriced_delta})
            cursor = right
        totals = ledger.totals
        totals["baseline_known"] = baseline_known
        totals["unpriced_intervals"] = gaps
        totals["energy_complete"] = (
            complete and (now.astimezone(UTC) - cursor).total_seconds() <= 900
        )
        totals["through"] = cursor.isoformat()
        complete = (
            complete
            and (now.astimezone(UTC) - cursor).total_seconds() <= 900
            and totals["unpriced_kwh"] < 1e-6
        )
        return totals, complete, reused

    def _calculate(self, now, start, end):
        raw = self.raw
        meter = self.meter_id
        schedules = self._intervals(now)
        today, today_complete, reused = self._today(now, schedules)
        include_fixed = self.billing.values["include_standing_fees"]
        fixed = self.billing.profile.monthly
        today_profile = self._profile_at(now.date())
        daily_fee = (
            standing_fees(now.date(), now.date(), lambda _: today_profile.monthly)
            if include_fixed and today_profile is not None
            else 0
        )
        paid_total, paid, missing_advances = advances(self.values, start, end)
        reference = (
            date.fromisoformat(self.values["reference_date"])
            if self.values["reference_date"]
            and self.values["reference_period_start"] == start.isoformat()
            else None
        )
        actual_energy = float(self.values["reference_energy"]) if reference else 0.0
        actual_cost = float(self.values["reference_cost"]) if reference else 0.0
        after = reference + timedelta(days=1) if reference else start
        missing_fee_days = 0
        if reference and not include_fixed:
            cursor = start
            while cursor <= reference:
                if self._profile_at(cursor) is None:
                    missing_fee_days += 1
                cursor += timedelta(days=1)
            actual_cost -= standing_fees(
                start,
                reference,
                lambda d: self._profile_at(d).monthly if self._profile_at(d) else 0,
            )
        cost_rows = {
            r["start"]: r.get("change") for r in raw["hourly"].get(raw["cost_id"], [])
        }
        if not self.contract_known and not self.values["historical_cost_entity"]:
            cost_rows.clear()
        if self.trial and not self.values["historical_cost_entity"]:
            saved_savings = {
                r["start"]: r.get("change")
                for r in raw["hourly"].get(raw.get("savings_id", ""), [])
            }
            cost_rows = {
                when: cost + saved_savings[when]
                for when, cost in cost_rows.items()
                if cost is not None and saved_savings.get(when) is not None
            }
        if not self.values["historical_cost_entity"]:
            # The first retained monetary bin may start halfway through an
            # import hour. Also never call partially unpriced ledger cost full.
            if cost_rows:
                cost_rows.pop(min(cost_rows))
            for row in raw["hourly"].get(raw["unpriced_id"], []):
                if row.get("change") is None or row["change"] > 1e-6:
                    cost_rows.pop(row["start"], None)
        energy_rows = raw["hourly"].get(meter, [])
        unknown_kwh = 0.0
        unpriced_intervals = []
        known_hours = set()
        reused_hours = 0
        timeline_cache = {}
        monthly = {}
        daily = {}
        hdo_reports = {}
        hdo_cost = hdo_kwh = 0.0
        for row in energy_rows:
            when = datetime.fromtimestamp(row["start"], now.tzinfo)
            energy = row.get("change")
            if (
                not after <= when.date() <= min(end, now.date() - timedelta(days=1))
                or energy is None
                or energy < 0
            ):
                continue
            known_hours.add(row["start"])
            actual_energy += energy
            variable = cost_rows.get(row["start"])
            bin_unpriced = 0.0
            if variable is not None and variable >= 0:
                reused_hours += 1
            else:
                variable, bin_unpriced = self._hour_cost(row, None, schedules, now, timeline_cache)
                estimate = timeline_cache.get("hdo_estimates", {}).get(row["start"])
                if estimate is not None:
                    report, amount, kwh = estimate
                    item = hdo_reports.setdefault(report["date"], {**report, "cost": 0.0, "kwh": 0.0})
                    item["cost"] += amount
                    item["kwh"] += kwh
                    hdo_cost += amount
                    hdo_kwh += kwh
                unknown_kwh += bin_unpriced
                if bin_unpriced > 1e-6:
                    unpriced_intervals.append({
                        "start": when.astimezone(UTC),
                        "end": when.astimezone(UTC) + timedelta(hours=1),
                        "kwh": bin_unpriced,
                    })
            actual_cost += variable
            bucket = monthly.setdefault(
                when.strftime("%Y-%m"), {"kwh": 0.0, "known_variable_cost": 0.0}
            )
            bucket["kwh"] += energy
            bucket["known_variable_cost"] += variable
            day_bucket = daily.setdefault(
                when.date(), {"kwh": 0.0, "variable": 0.0, "hours": 0, "unpriced": 0.0}
            )
            day_bucket["kwh"] += energy
            day_bucket["variable"] += variable
            day_bucket["hours"] += 1
            day_bucket["unpriced"] += bin_unpriced
        past_end = min(end, now.date() - timedelta(days=1))
        required_hours = max(
            0,
            (
                datetime.combine(
                    past_end + timedelta(days=1), time.min, tzinfo=now.tzinfo
                ).timestamp()
                - datetime.combine(after, time.min, tzinfo=now.tzinfo).timestamp()
            )
            / 3600,
        )
        coverage = len(known_hours) / required_hours if required_hours else 1.0
        if include_fixed and after <= past_end:
            cursor = after
            while cursor <= past_end:
                if self._profile_at(cursor) is None:
                    missing_fee_days += 1
                cursor += timedelta(days=1)
            actual_cost += standing_fees(
                after,
                past_end,
                lambda d: self._profile_at(d).monthly if self._profile_at(d) else 0,
            )
        if after <= now.date() <= end:
            actual_energy += today["energy_kwh"] + today["unpriced_kwh"]
            actual_cost += today["actual_cost"] + daily_fee
        current_day_in_period = after <= now.date() <= end
        if current_day_in_period and include_fixed and today_profile is None:
            missing_fee_days += 1
        period_complete = (
            coverage >= 1
            and unknown_kwh < 1e-6
            and hdo_kwh < 1e-6
            and missing_fee_days == 0
            and (today_complete or not current_day_in_period)
        )
        revenue = raw["hourly"].get(raw["revenue_id"], [])
        period_revenue_rows = [
            r
            for r in revenue
            if start <= datetime.fromtimestamp(r["start"], now.tzinfo).date() <= end
            and r.get("change") is not None
        ]
        period_revenue = (
            sum(r["change"] for r in period_revenue_rows)
            if period_revenue_rows
            else None
        )
        revenue_until = max(
            (
                datetime.fromtimestamp(r["start"], now.tzinfo).isoformat()
                for r in period_revenue_rows
            ),
            default=None,
        )
        today_revenue_rows = [
            r
            for r in period_revenue_rows
            if datetime.fromtimestamp(r["start"], now.tzinfo).date() == now.date()
        ]
        today_revenue = (
            sum(r["change"] for r in today_revenue_rows) if today_revenue_rows else None
        )
        deduct = self.values["deduct_shared_income"]
        gross_today = (
            today["actual_cost"] + daily_fee
            if today_complete and (not include_fixed or today_profile is not None)
            else None
        )
        net_today = (
            gross_today - (today_revenue if deduct else 0)
            if gross_today is not None and (not deduct or today_revenue is not None)
            else None
        )
        profile = consumption_profile(energy_rows, now, now.tzinfo)
        bills = json.loads(self.values["settled_bills"])
        history_months = {}
        for row in energy_rows:
            when = datetime.fromtimestamp(row["start"], now.tzinfo)
            if row.get("change") is None or row["change"] < 0:
                continue
            bucket = history_months.setdefault(
                when.strftime("%Y-%m"), {"kwh": 0.0, "hours": 0, "source": "recorder"}
            )
            bucket["kwh"] += row["change"]
            bucket["hours"] += 1
        for bill in bills:
            for row in bill.get("months", []):
                history_months[row["month"]] = {
                    "kwh": row["nt_kwh"] + row["vt_kwh"],
                    "nt_kwh": row["nt_kwh"],
                    "vt_kwh": row["vt_kwh"],
                    "source": "settled_bill",
                }
        for month, bucket in history_months.items():
            first = date.fromisoformat(month + "-01")
            last = first.replace(day=monthrange(first.year, first.month)[1])
            hours = (
                datetime.combine(
                    last + timedelta(days=1), time.min, tzinfo=now.tzinfo
                ).timestamp()
                - datetime.combine(first, time.min, tzinfo=now.tzinfo).timestamp()
            ) / 3600
            bucket["complete"] = (
                bucket["source"] == "settled_bill" or bucket.get("hours", 0) == hours
            )
            bucket["dynamic_active"] = bool(
                self.values["dynamic_start"]
                and last >= date.fromisoformat(self.values["dynamic_start"])
            )
        for item in profile:
            item["source"] = "recorder"
            if item["daily_kwh"] is None:
                matches = [
                    r
                    for b in bills
                    for r in b.get("months", [])
                    if date.fromisoformat(r["month"] + "-01").month == item["month"]
                ]
                if matches:
                    latest = max(matches, key=lambda r: r["month"])
                    year, month = map(int, latest["month"].split("-"))
                    item["daily_kwh"] = (
                        latest["nt_kwh"] + latest["vt_kwh"]
                    ) / monthrange(year, month)[1]
                    item["source"] = "settled_bill"
        settled = next(
            (
                b
                for b in bills
                if b["start"] == start.isoformat() and b["end"] == end.isoformat()
            ),
            None,
        )
        if settled:
            hdo_cost = hdo_kwh = 0.0
            hdo_reports.clear()
            actual_energy = settled["energy_kwh"]
            actual_cost = settled["cost"] - (
                0 if include_fixed else settled.get("fixed_cost", 0)
            )
            period_complete = include_fixed or "fixed_cost" in settled
            coverage = 1.0
            unknown_kwh = 0.0
        remaining, missing_months = remaining_import(
            profile, max(start, now.date() + timedelta(days=1)), end
        )
        through = datetime.fromisoformat(
            today.get("through") or now.isoformat()
        ).astimezone(now.tzinfo)
        daily_means = {r["month"]: r["daily_kwh"] for r in profile}
        remaining_today = 0.0
        if start <= now.date() <= end:
            following = datetime.combine(
                now.date() + timedelta(days=1), time.min, tzinfo=now.tzinfo
            )
            midnight = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
            mean = daily_means[now.month]
            if mean is None:
                remaining = None
                missing_months = sorted(set(missing_months) | {now.month})
            else:
                remaining_today = (
                    mean
                    * max(0, following.timestamp() - through.timestamp())
                    / (following.timestamp() - midnight.timestamp())
                )
                if remaining is not None:
                    remaining += remaining_today
        # Krátký výhled zůstává podmínkou predikce i záložní metodou.
        # Při neúplném budoucím HDO cenu neodvozujeme jen z minulosti.
        price_key = "without_dynamic_kwh" if self.trial else "price_kwh"
        future_prices = [r for r in self.billing.timeline if r[price_key] is not None]
        duration = sum((r["end"] - r["start"]).total_seconds() for r in future_prices)
        forecast_complete = bool(future_prices) and all(
            r[price_key] is not None for r in self.billing.timeline if r["end"] > now
        )
        mean_price = (
            sum(
                r[price_key] * (r["end"] - r["start"]).total_seconds()
                for r in future_prices
            )
            / duration
            if duration and forecast_complete and self.contract_known
            else None
        )
        def fee_at(day):
            # Částka v Kč za místní den, ve shodě s křivkou skutečných nákladů.
            if not include_fixed:
                return 0.0
            tariff = self._profile_at(day)
            return tariff.monthly / monthrange(day.year, day.month)[1] if tariff else None

        days = {} if settled else closed_days(
            after, past_end, daily, hdo_reports, now.tzinfo, fee_at
        )
        reports = monthly_reports(
            days, daily, period_revenue_rows,
            [] if self.trial else raw["hourly"].get(raw.get("savings_id", ""), []),
            now.tzinfo,
        )
        short_price = mean_price
        sample = None
        # Staré ceny se nesmějí přenést přes změnu smlouvy či ceníku.
        # V režimu na zkoušku ani pro cizí nákladovou statistiku nepoužíváme
        # historickou směs pásem. Budoucí revize rovněž vylučuje tento model.
        if (mean_price is not None and current_day_in_period and not settled
                and not self.trial and not self.values["historical_cost_entity"]
                and self.values["current_price_start"] and self.values["dynamic_start"]
                and self.billing.values["dynamic_pricing"]):
            limits = [date.fromisoformat(self.values[k])
                      for k in ("current_price_start", "dynamic_start")]
            for edge in self.billing.strategy.change_times():
                activation = edge.astimezone(now.tzinfo)
                if activation.date() <= end:
                    limits.append(activation.date() + timedelta(days=int(activation.time() != time.min)))
            sample = price_sample(days, daily, now.date(), max(limits))
            if sample:
                mean_price = sample["price"]
        # Náhradní ocenění je samostatná orientační větev. Nikdy neopravuje
        # period_complete, actual_cost ani ověřený archiv. Základ obsahuje jen
        # spotřebu po kontrolním odečtu, takže odečet nepřičítáme podruhé.
        gaps = unpriced_intervals + (
            today.get("unpriced_intervals", []) if current_day_in_period else []
        )
        gaps = [{**g, "start": g["start"].astimezone(now.tzinfo),
                 "end": g["end"].astimezone(now.tzinfo)} for g in gaps]
        missing_cost_energy = unknown_kwh + (
            today["unpriced_kwh"] if current_day_in_period else 0
        )
        blockers = []
        if coverage < 1 or (current_day_in_period and not today.get("energy_complete", today_complete)):
            blockers.append("energy_history_gap")
        if missing_fee_days:
            blockers.append("price_profile_missing")
        if not self.contract_known:
            blockers.append("contract_unconfirmed")
        if remaining is None:
            blockers.append("consumption_profile_missing")
        if mean_price is None:
            blockers.append("future_price_missing")
        if missing_cost_energy > 1e-6 and not self.values["estimate_bill"]:
            blockers.append("estimate_not_enabled")
        estimated_cost = 0.0 if period_complete else None
        ratio, ratio_bill = None, None
        if not period_complete and not blockers and missing_cost_energy > 1e-6:
            try:
                ratio, ratio_bill = selected_ratio(bills, self.values["estimate_bill"], start)
                if ratio is None:
                    blockers.append("estimate_bill_invalid")
                elif abs(sum(g["kwh"] for g in gaps) - missing_cost_energy) > 1e-6:
                    blockers.append("unpriced_intervals_missing")
                else:
                    calculator = getattr(self, "_calculation_coordinator", self.coordinator)
                    dynamic_start = self.values["dynamic_start"]
                    # Neznámé datum aktivace dynamiky nelze nahradit dnešním stavem.
                    if self.billing.values["dynamic_pricing"] and not self.trial and not dynamic_start:
                        blockers.append("contract_unconfirmed")
                    else:
                        estimated_cost = estimate_gaps(
                            gaps, ratio, self._profile_at,
                            lambda when: calculator._current_window(
                                when.astimezone(now.tzinfo)
                            ).modifier_percent,
                            lambda day: self.billing.values["dynamic_pricing"] and not self.trial
                            and bool(dynamic_start) and day >= date.fromisoformat(dynamic_start),
                            strategy_at=lambda day: self.billing.strategy if self._strategy_for_day(day) else None,
                        )
                        if estimated_cost is None:
                            blockers.append("historical_price_missing")
            except (KeyError, TypeError, ValueError):
                blockers.append("estimate_bill_invalid")
        if not period_complete and missing_cost_energy <= 1e-6:
            if hdo_kwh > 1e-6 and not blockers:
                estimated_cost = 0.0
            else:
                blockers.append("accounting_incomplete")
        approximate = not period_complete and estimated_cost is not None and not blockers
        forecast_base = actual_cost + hdo_cost + (estimated_cost or 0)
        projection = (
            forecast_base + remaining * mean_price
            if (period_complete or approximate) and remaining is not None and mean_price is not None
            and self.contract_known
            else None
        )
        if projection is not None and include_fixed:
            projection += standing_fees(
                max(start, now.date() + timedelta(days=1)), end, lambda _: fixed
            )
        actual_series = []
        if reference:
            timestamp = (
                datetime.combine(
                    reference + timedelta(days=1), time.min, tzinfo=now.tzinfo
                ).timestamp()
                * 1000
            )
            checkpoint_cost = float(self.values["reference_cost"])
            if not include_fixed:
                checkpoint_cost -= standing_fees(
                    start,
                    reference,
                    lambda d: self._profile_at(d).monthly if self._profile_at(d) else 0,
                )
            actual_series.append([timestamp, checkpoint_cost])
        else:
            checkpoint_cost = 0.0
        cursor = after
        prefix_complete = True
        while cursor <= past_end:
            data = daily.get(cursor)
            following = datetime.combine(
                cursor + timedelta(days=1), time.min, tzinfo=now.tzinfo
            )
            midnight = datetime.combine(cursor, time.min, tzinfo=now.tzinfo)
            hours = (following.timestamp() - midnight.timestamp()) / 3600
            price_profile = self._profile_at(cursor)
            if (
                not data
                or data["hours"] != hours
                or data["unpriced"] > 1e-6
                or (include_fixed and price_profile is None)
            ):
                prefix_complete = False
                break
            checkpoint_cost += data["variable"] + (
                price_profile.monthly / monthrange(cursor.year, cursor.month)[1]
                if include_fixed
                else 0
            )
            actual_series.append([following.timestamp() * 1000, checkpoint_cost])
            cursor += timedelta(days=1)
        if prefix_complete and current_day_in_period and today_complete:
            actual_series.append([through.timestamp() * 1000, actual_cost])
        forecast_series = []
        if settled:
            timestamp = (
                datetime.combine(
                    end + timedelta(days=1), time.min, tzinfo=now.tzinfo
                ).timestamp()
                * 1000
            )
            actual_series = [[timestamp, actual_cost]]
        if projection is not None and now.date() <= end:
            forecast_series.append([through.timestamp() * 1000, forecast_base])
            projected = forecast_base + remaining_today * mean_price
            cursor = max(start, now.date() + timedelta(days=1))
            while cursor <= end:
                projected += daily_means[cursor.month] * mean_price
                if include_fixed:
                    projected += fixed / monthrange(cursor.year, cursor.month)[1]
                if (
                    cursor.day == monthrange(cursor.year, cursor.month)[1]
                    or cursor == end
                ):
                    timestamp = (
                        datetime.combine(
                            cursor + timedelta(days=1), time.min, tzinfo=now.tzinfo
                        ).timestamp()
                        * 1000
                    )
                    forecast_series.append([timestamp, projected])
                cursor += timedelta(days=1)
        advance_paid_series, advance_planned_series = [], []
        planned_running, paid_running = 0.0, 0.0
        for row in sorted(
            json.loads(self.values["monthly_advances"]), key=lambda r: r["month"]
        ):
            month = date.fromisoformat(row["month"] + "-01")
            if not start.replace(day=1) <= month <= end:
                continue
            last = month.replace(day=monthrange(month.year, month.month)[1])
            timestamp = (
                datetime.combine(
                    last + timedelta(days=1), time.min, tzinfo=now.tzinfo
                ).timestamp()
                * 1000
            )
            planned_running += row["amount"]
            advance_planned_series.append([timestamp, planned_running])
            if advance_paid_amount(row) > 0:
                paid_running += advance_paid_amount(row)
                advance_paid_series.append([timestamp, paid_running])
        if self.values["advance_mode"] == "annual" and (
            abs(planned_running - paid_total) > 1e-6 or abs(paid_running - paid) > 1e-6
        ):
            advance_paid_series = [[now.timestamp() * 1000, paid]]
            advance_planned_series = [
                [
                    datetime.combine(
                        end + timedelta(days=1), time.min, tzinfo=now.tzinfo
                    ).timestamp()
                    * 1000,
                    paid_total,
                ]
            ]
        projected_net = (
            projection - (period_revenue if deduct else 0)
            if projection is not None and (not deduct or period_revenue is not None)
            else None
        )
        return {
            "daily_import_energy": today["energy_kwh"] + today["unpriced_kwh"]
            if today.get("energy_complete", today_complete)
            else None,
            "daily_import_cost_backfilled": today["actual_cost"]
            if today_complete
            else None,
            "daily_cost_backfilled": gross_today,
            "daily_savings_backfilled": today["without_cost"] - today["actual_cost"]
            if today_complete and not self.trial and today.get("baseline_known", True)
            else None,
            "daily_shared_income": today_revenue,
            "daily_net_cost": net_today,
            "period_import_energy": actual_energy
            if coverage >= 1
            and (
                today.get("energy_complete", today_complete)
                or not current_day_in_period
            )
            else None,
            "period_gross_cost": actual_cost if period_complete else None,
            "period_shared_income": period_revenue,
            "advance_payments_total": paid_total,
            "advance_payments_paid": paid,
            "forecast_import_energy": actual_energy + remaining
            if coverage >= 1
            and (
                today.get("energy_complete", today_complete)
                or not current_day_in_period
            )
            and remaining is not None
            else None,
            "forecast_gross_cost": projection,
            "forecast_net_cost": projected_net,
            "forecast_balance": paid_total - projected_net
            if projected_net is not None and not missing_advances
            else None,
            "consumption_profile": "complete" if not missing_months else "incomplete",
            "accounting_status": "contract_unconfirmed"
            if not self.contract_known
            else "complete"
            if period_complete
            else "incomplete",
            "metadata": {
                "billing_start": start.isoformat(),
                "entry_id": self.coordinator.entry.entry_id
                if hasattr(self.coordinator, "entry")
                else None,
                "advance_mode": self.values["advance_mode"],
                "monthly_advances": period_advances(
                    self.values["monthly_advances"], start, end
                ),
                "automatic_advances": self.values["automatic_advances"],
                "automatic_advances_from": self.values["automatic_advances_from"]
                or None,
                "billing_end": end.isoformat(),
                "dynamic_start": self.values["dynamic_start"] or None,
                "dynamic_contract_mode": self.values["dynamic_contract_mode"],
                "trial_refund_included": False,
                "current_price_start": self.values["current_price_start"] or None,
                "reference_date": self.values["reference_date"] or None,
                "daily_complete": today_complete,
                "daily_energy_complete": today.get("energy_complete", today_complete),
                "today_through": today.get("through"),
                "daily_fixed_included": daily_fee,
                "include_standing_fees": include_fixed,
                "deduct_shared_income": deduct,
                "statistics_read_at": self.last_read.isoformat(),
                "period_energy_coverage": round(coverage, 6),
                "unpriced_period_kwh": unknown_kwh,
                "missing_fee_days": missing_fee_days,
                "known_period_cost": actual_cost,
                "known_period_energy": actual_energy,
                "daily_known_import_cost": today["actual_cost"],
                "daily_unpriced_kwh": today["unpriced_kwh"],
                "reused_cost_hours": reused_hours,
                "reused_today_intervals": reused,
                "energy_source": meter,
                "cost_source": raw["cost_id"],
                "default_cost_source_matches_energy": meter
                == self.billing.values["import_energy_entity"],
                "shared_income_statistic_id": raw["revenue_id"],
                "shared_income_known_until": revenue_until,
                "shared_income_forecast_method": "known_revenue_only_no_future_income_assumed",
                "missing_advance_months": missing_advances,
                "missing_profile_months": missing_months,
                # Pro zveřejnění odhadu není nutná úplná prognóza.
                "historical_hdo_estimate_cost": hdo_cost,
                "historical_hdo_estimate_kwh": hdo_kwh,
                "historical_hdo_estimates": list(hdo_reports.values()),
                "forecast_approximate": approximate,
                "estimated_history_cost": hdo_cost + estimated_cost if approximate else None,
                "estimated_history_kwh": hdo_kwh + missing_cost_energy if approximate else 0,
                "estimate_method": "bill_nt_vt_ratio_with_valid_prices_and_local_dynamic_bands" if approximate and ratio_bill else "historical_hdo_14_days" if approximate else None,
                "estimate_bill_period": (ratio_bill["start"] + "/" + ratio_bill["end"]) if approximate and ratio_bill else None,
                "estimate_nt_ratio": ratio if approximate else None,
                "forecast_blockers": sorted(set(blockers)) if projection is None else [],
                "unpriced_intervals": [
                    {"start": g["start"].isoformat(), "end": g["end"].isoformat(),
                     "kwh": g["kwh"],
                     "reason": "historical_price_missing" if self._profile_at(
                         g["start"].astimezone(now.tzinfo).date()) is None else "historical_hdo_missing"}
                    for g in gaps
                ],
                "forecast_method": "seasonal_demand_weighted_28d" if sample
                else "seasonal_daily_demand_with_current_two_day_mean_price",
                "monthly_reports": reports,
                "price_sample": sample,
                "short_price": short_price,
                # Rozptyl scénářů mění pouze cenu zbývající energie.
                # Znaménko salda je kladné pro přeplatek, záporné pro doplatek.
                "balance_scenarios": sorted(
                    paid_total - projected_net - remaining * (price - mean_price)
                    for price in [*sample["weeks"], short_price]
                ) if sample and projected_net is not None and not missing_advances else [],
                "forecast_price_kwh": mean_price,
                "cost_actual_series": actual_series,
                "cost_forecast_series": forecast_series,
                "advance_paid_series": advance_paid_series,
                "advance_planned_series": advance_planned_series,
                "consumption_profile": profile,
                "months": monthly,
                "history_months": history_months,
                "settled_bills": bills,
                "historical_method": "compatible_monetary_statistics_then_historical_hdo_then_verified_archive",
            },
        }
