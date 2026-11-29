"""Přejímka odhadu historického HDO se syntetickou spotřebou a revizemi."""

from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import holidays
import pytest
from homeassistant.auth.const import GROUP_ID_READ_ONLY
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from custom_components.cez_dynamic_tariff.accounting_archive import AccountingArchive
from custom_components.cez_dynamic_tariff.accounting_services import register_services
from custom_components.cez_dynamic_tariff.const import DOMAIN
from custom_components.cez_dynamic_tariff.historical_hdo import (
    bounds,
    index_schedules,
    infer_schedule,
)
from custom_components.cez_dynamic_tariff.pricing import HdoInterval
from tests_homeassistant.test_accounting_recovery import (
    LEFT,
    NOW,
    MockConfigEntry,
    raw_data,
    ready,
)
from tests_homeassistant.test_settlement import TZ


def sample_days(target, is_holiday=lambda day: False):
    day = target
    for _ in range(14):
        day -= timedelta(days=1)
        while (day.weekday() >= 5) != (target.weekday() >= 5) or is_holiday(day):
            day -= timedelta(days=1)
        yield day


def sample_rows(day, split=30):
    left, right = bounds(day, TZ)
    middle = left + timedelta(minutes=split)
    return [HdoInterval(left, middle, "NT"), HdoInterval(middle, right, "VT")]


@pytest.mark.parametrize("target", [date(2026, 10, 1), date(2026, 10, 11)])
def test_full_local_patterns_and_conflicts(target):
    dates = list(sample_days(target))
    schedules = [(bounds(day, TZ)[0], sample_rows(day)) for day in dates]

    def estimate(sources, known=(), **options):
        return infer_schedule(target, TZ, index_schedules(sources, TZ), known,
                              options.pop("holiday", lambda day: False),
                              source_ok=options.pop("source_ok", True), **options)

    inferred, report = estimate(schedules)
    assert inferred == sample_rows(target)
    assert report["complete"] == 14
    assert report["dates"][-1] == dates[-1].isoformat()
    assert dates[-1].month != target.month
    assert estimate(schedules[:-1])[1]["complete"] == 13
    assert estimate(schedules[:-1] + [(schedules[-1][0], sample_rows(dates[-1], 31))])[1][
        "reason"
    ] == "different_samples"
    left, right = bounds(target, TZ)
    assert estimate(schedules, [HdoInterval(left + timedelta(hours=5), right, "NT")])[1][
        "reason"
    ] == "target_conflict"
    assert estimate(schedules, other_days=[dates[0]])[1]["reason"] == "source_unverified_or_changed"
    assert estimate(schedules, holiday=lambda day: day == target)[1]["reason"] == "holiday_target"
    assert dates[0].isoformat() not in estimate(schedules, holiday=lambda day: day == dates[0])[1]["dates"]


def test_clock_change_rejected():
    _, report = infer_schedule(date(2026, 10, 25), TZ, {}, [], lambda day: False, source_ok=True)
    assert report["reason"] == "clock_change"


async def test_historical_hdo_mixed_hour_after_restart_and_true_revision(hass):
    hass.states.async_set("sensor.schedule", "ready")
    obj = await ready(hass)
    source = obj._hdo_identity
    assert source
    raw = raw_data(schedule=False)
    raw["hourly"]["sensor.import"] = [{"start": LEFT.timestamp(), "change": 2.0}]
    for day in sample_days(LEFT.date(), holidays.country_holidays("CZ").__contains__):
        assert obj.archive.save_schedule(source, bounds(day, TZ)[0], sample_rows(day))

    # První skutečný interval začíná po půlnoci. Odhad ocení první půlhodinu.
    rows = sample_rows(LEFT.date())
    assert obj.archive.save_schedule(source, rows[0].start, rows[1:])
    obj._load_raw = lambda *args, **kwargs: _raw(raw)
    await obj.async_refresh(NOW, force=True)
    meta = obj.result["metadata"]
    assert meta["historical_hdo_estimate_kwh"] == pytest.approx(1)
    assert meta["historical_hdo_estimates"][0]["complete"] == 14
    assert meta["unpriced_period_kwh"] == 0
    assert meta["historical_hdo_estimate_cost"] == pytest.approx(
        obj.billing.profile.price("NT", -10, True)
    )
    assert meta["known_period_cost"] >= obj.billing.profile.price("VT", -10, True)
    assert obj.archive.cost(obj._cost_revision, LEFT.timestamp(), 2.0) is None

    restored = await ready(hass)
    restored.archive = AccountingArchive(obj.archive.snapshot())
    restored._load_raw = obj._load_raw
    await restored.async_refresh(NOW, force=True)
    assert restored.result["metadata"]["historical_hdo_estimates"] == meta["historical_hdo_estimates"]
    # Rozšířená původní revize doplní druhou půlhodinu při stejném razítku.
    assert restored.archive.save_schedule(source, rows[0].start, rows)
    await restored.async_refresh(NOW, force=True)
    new = restored.result["metadata"]
    assert new["historical_hdo_estimate_kwh"] == 0
    assert new["unpriced_period_kwh"] == 0
    assert restored.archive.cost(restored._cost_revision, LEFT.timestamp(), 2.0) is not None
    assert new["known_period_cost"] == pytest.approx(meta["known_period_cost"] + meta["historical_hdo_estimate_cost"])


async def _raw(raw):
    """Každé čtení vrací čerstvá data, protože backfill doplňuje vlastní archiv."""
    return deepcopy(raw)


async def test_october_gap_stays_unpriced(hass):
    day = date(2026, 10, 11)
    left, _ = bounds(day, TZ)
    now = (left + timedelta(days=1)).astimezone(TZ)
    hass.states.async_set("sensor.schedule", "ready")
    obj = await ready(hass)
    raw = raw_data(schedule=False)
    raw["closed_hour"] = now
    raw["midnight"] = now
    raw["hourly"]["sensor.import"] = [
        {"start": (left + timedelta(hours=i)).timestamp(), "change": kwh}
        for i, kwh in enumerate([1.5] * 14 + [1.61])
    ]
    obj._load_raw = lambda *args, **kwargs: _raw(raw)
    await obj.async_refresh(now, force=True)
    meta = obj.result["metadata"]
    assert meta["unpriced_period_kwh"] == pytest.approx(22.61)
    assert len(meta["unpriced_intervals"]) == 15
    assert meta["historical_hdo_estimate_cost"] == 0
    assert meta["historical_hdo_estimates"][0]["complete"] == 0


async def test_original_backup_repairs_all_measured_gaps_for_selected_days(
    hass, hass_admin_user, freezer
):
    """Orientační vzorky chybí, jeden původní rozvrh ocení všech 15 hodin."""
    day = date(2026, 10, 11)
    left, right = bounds(day, TZ)
    now = right.astimezone(TZ)
    freezer.move_to(now)
    hass.states.async_set("sensor.schedule", "ready")
    obj = await ready(hass)
    raw = raw_data(schedule=False)
    raw["closed_hour"] = raw["midnight"] = now
    raw["hourly"]["sensor.import"] = [
        {"start": (left + timedelta(hours=i)).timestamp(), "change": kwh}
        for i, kwh in enumerate([1.5] * 14 + [1.61])
    ]
    obj._load_raw = AsyncMock(side_effect=lambda *args, **kwargs: deepcopy(raw))
    await obj.async_refresh(now, force=True)
    previous = obj.result["metadata"]
    assert previous["unpriced_period_kwh"] == pytest.approx(22.61)
    snapshots = [{
        "last_update": left.isoformat(),
        "schedule": [{"start": left.isoformat(), "end": right.isoformat(), "tariff": "NT"}],
    }]
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(billing=SimpleNamespace(settlement=obj))
    register_services(hass)
    data = {
        "source_entity": "sensor.schedule", "reference": "test backup",
        "snapshots": snapshots, "start": day.isoformat(), "end": day.isoformat(),
    }
    viewer = await hass.auth.async_create_user("viewer", group_ids=[GROUP_ID_READ_ONLY])
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN, "import_historical_hdo", data, blocking=True, context=Context(user_id=viewer.id),
        )
    await hass.services.async_call(
        DOMAIN, "import_historical_hdo", data, blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    await obj._backfill_task
    meta = obj.result["metadata"]
    assert meta["unpriced_period_kwh"] == 0
    assert meta["historical_hdo_estimate_kwh"] == 0
    assert meta["known_period_cost"] > previous["known_period_cost"]
    saved = obj.archive.snapshot()
    assert AccountingArchive(saved).data["schedule_origins"][obj._hdo_identity] == {
        str(left.timestamp()): ["test backup"],
    }


async def test_original_import_rejects_wrong_source_conflict_and_failed_save(hass, freezer):
    """Chybný doklad ani chyba disku nesmějí přepsat platnou revizi."""
    freezer.move_to(NOW)
    hass.states.async_set("sensor.schedule", "ready")
    obj = await ready(hass)
    day = LEFT.date()
    left, right = bounds(day, TZ)
    assert obj.archive.save_schedule(obj._hdo_identity, left, [HdoInterval(left, right, "NT")])
    initial = obj.archive.snapshot()
    snap = {"last_update": left.isoformat(), "schedule": [
        {"start": left.isoformat(), "end": right.isoformat(), "tariff": "VT"},
    ]}
    earlier = {**snap, "last_update": (left - timedelta(hours=1)).isoformat()}
    args = {"reference": "test backup", "snapshots": [earlier, snap], "start": day, "end": day}
    with pytest.raises(HomeAssistantError, match="Zdroj"):
        await obj.async_import_historical_hdo(source_entity="sensor.other", **args)
    with pytest.raises(HomeAssistantError, match="Rozpor"):
        await obj.async_import_historical_hdo(source_entity="sensor.schedule", **args)
    assert obj.archive.snapshot() == initial
    obj._persist = AsyncMock(side_effect=OSError("disk"))
    args["snapshots"] = [earlier]
    with pytest.raises(OSError, match="disk"):
        await obj.async_import_historical_hdo(source_entity="sensor.schedule", **args)
    assert obj.archive.snapshot() == initial
    assert obj._backfill_task is None


def test_origin_survives_schedule_retention():
    """Opravený původní podklad je k dispozici i při pozdějším přepočtu."""
    archive = AccountingArchive()
    rows = sample_rows(LEFT.date())
    first, later = LEFT, LEFT + timedelta(hours=1)
    assert archive.save_schedule("source", first, rows)
    assert archive.save_schedule("source", later, rows)
    archive.data["schedule_origins"] = {"source": {str(first.timestamp()): ["test backup"]}}
    archive.prune((later + timedelta(days=2)).timestamp())
    reopened = AccountingArchive(archive.snapshot())
    assert set(reopened.data["schedules"]["source"]) == {str(first.timestamp())}


async def test_selected_historical_day_is_priced_outside_accounting_period(hass, freezer):
    """Výběr dne se oceňuje i před aktuálním účetním obdobím."""
    freezer.move_to(NOW)
    obj = await ready(hass)
    day = LEFT.date() - timedelta(days=1)
    left, right = bounds(day, TZ)
    raw = raw_data(schedule=False)
    raw["hourly"]["sensor.import"] = [
        {"start": (left + timedelta(hours=i)).timestamp(), "change": 1.0} for i in range(24)
    ]
    obj._load_raw = AsyncMock(side_effect=lambda *args, **kwargs: deepcopy(raw))
    snapshots = [{"last_update": left.isoformat(), "schedule": [
        {"start": left.isoformat(), "end": right.isoformat(), "tariff": "NT"},
    ]}]
    await obj.async_import_historical_hdo(
        source_entity="sensor.schedule", reference="test backup",
        snapshots=snapshots, start=day, end=day,
    )
    await obj._backfill_task
    assert obj.archive.cost(obj._cost_revision, left.timestamp(), 1.0) is not None
    assert obj.backfill_state["status"] == "completed"
    assert obj.backfill_state["gaps"] == []
    assert "energy_history_gap" in obj.result["metadata"]["reason_codes"]
