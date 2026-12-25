"""Skutečný HA: plánovaná aktivace, restart, semafor a návaznost měření."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

# Obě testovací prostředí instalují pouze svůj odpovídající plugin.
try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )
except ModuleNotFoundError as error:
    if error.name != "pytest_homeassistant":
        raise
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

from custom_components.cez_dynamic_tariff.band_pricing import record_change
from custom_components.cez_dynamic_tariff.const import DOMAIN
from custom_components.cez_dynamic_tariff.price_list import parse_price_list
from custom_components.cez_dynamic_tariff.pricing import PROFILE_DEFAULTS

spec = importlib.util.spec_from_file_location(
    "_band_lifecycle_fixture", Path(__file__).parents[1] / "tests/price_list_fixture.py"
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


async def setup_pricing(hass: HomeAssistant, freezer, *, fixed=True, planned=True, at='2026-10-22T01:00:00Z'):
    """Měříme syntetický odběr jednoho NT, bez přístupu k živému HA či síti."""
    freezer.move_to(at)
    await hass.config.async_set_time_zone("Europe/Prague")
    now = datetime.now(UTC)
    options = {
        **PROFILE_DEFAULTS,
        "pricing_enabled": True,
        "dynamic_pricing": True,
        "hdo_entity": "binary_sensor.test_hdo",
        "hdo_valid_entity": "binary_sensor.test_valid",
        "hdo_schedule_entity": "sensor.test_hdo_schedule",
        "import_energy_entity": "sensor.test_import",
    }
    hass.states.async_set(options["hdo_entity"], "on")
    hass.states.async_set(options["hdo_valid_entity"], "on")
    hass.states.async_set(
        options["hdo_schedule_entity"],
        "ready",
        {
            "last_update": now.isoformat(),
            "schedule": [
                {
                    "start": (now - timedelta(hours=3)).isoformat(),
                    "end": (now + timedelta(days=3)).isoformat(),
                    "tariff": "NT",
                }
            ],
        },
    )
    hass.states.async_set(
        options["import_energy_entity"],
        "100",
        {"unit_of_measurement": "kWh", "device_class": "energy"},
    )
    if fixed:
        result = parse_price_list(
            fixture.make_pdf(dynamic="2years", effective="1. 6. 2026"), "D57d", 25, 3
        )
        profile = {
            "id": "synthetic-two-years",
            "product": result.product,
            "schedules": result.schedules,
            "rates": result.rates,
            "trade_effective": result.trade_effective,
            "distribution_effective": result.distribution_effective,
            "annual_import_kwh": 10000,
        }
        options.update(
            {"fixed_price_profiles": [profile], "fixed_profile_id": profile["id"]}
        )
        if planned:
            options = record_change(
                options,
                {**options, "tariff_mode": "fixed_bands"},
                PROFILE_DEFAULTS,
                now,
                now + timedelta(seconds=77),
            )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test",
        unique_id=DOMAIN,
        data={"name": "Test", "base_price_kwh": 2.5},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_planned_activation_survives_reload_and_prices_crossing_sample(
    hass, freezer
):
    """Dvě kWh přes hranici 77 s mají dvě ceny; restart neztratí první odečet."""
    with patch(
        "custom_components.cez_dynamic_tariff.coordinator.holidays.country_holidays",
        return_value=set(),
    ):
        entry = await setup_pricing(hass, freezer)
        prefix = f"sensor.{DOMAIN}_"
        selection = f"select.{DOMAIN}_tariff_mode"
        assert hass.states.get(selection).state == "percentage"
        assert float(hass.states.get(prefix + "total_price").state) == 1.89894
        freezer.tick(timedelta(seconds=30))
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.runtime_data.billing.ledger.previous is not None
        freezer.tick(timedelta(seconds=90))
        async_fire_time_changed(hass, datetime.now(UTC))
        await hass.async_block_till_done()
        assert hass.states.get(selection).state == "fixed_bands"
        assert float(hass.states.get(prefix + "total_price").state) == 2.22394
        assert float(hass.states.get(prefix + "allocated_price").state) == 3.244504
        assert hass.states.get(prefix + "active_price_level").state == "super_cheap"
        assert hass.states.get(prefix + "current_modifier").state == "-50"
        hass.states.async_set(
            "sensor.test_import",
            "102",
            {"unit_of_measurement": "kWh", "device_class": "energy"},
        )
        await hass.async_block_till_done()
        await entry.runtime_data.async_refresh()
        expected = 2 * (77 * 1.89894 + 43 * 2.22394) / 120
        assert (
            abs(entry.runtime_data.billing.ledger.totals["actual_cost"] - expected)
            < 1e-9
        )
        # Peněžní senzor publikuje šest desetinných míst; ledger je přesnější.
        assert float(hass.states.get(prefix + "actual_cost").state) == round(
            expected, 6
        )
        hass.states.async_set("binary_sensor.test_valid", "off")
        await hass.async_block_till_done()
        await entry.runtime_data.async_refresh()
        assert hass.states.get(prefix + "total_price").state == "unknown"
        assert hass.states.get(prefix + "active_price_level").state == "unknown"


async def test_selector_requires_profile(hass, freezer):
    with patch(
        "custom_components.cez_dynamic_tariff.coordinator.holidays.country_holidays",
        return_value=set(),
    ):
        entry = await setup_pricing(hass, freezer, fixed=False)
        selection = f"select.{DOMAIN}_tariff_mode"
        try:
            await hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": selection, "option": "fixed_bands"},
                blocking=True,
            )
        except HomeAssistantError:
            pass
        else:
            raise AssertionError("Bez profilu se pevný režim nesmí aktivovat.")
        assert not entry.options.get("pricing_events")


async def test_same_selected_mode_can_be_activated_immediately(hass, freezer):
    with patch(
        "custom_components.cez_dynamic_tariff.coordinator.holidays.country_holidays",
        return_value=set(),
    ):
        entry = await setup_pricing(hass, freezer)
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": f"select.{DOMAIN}_tariff_mode", "option": "fixed_bands"},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert len(entry.options["pricing_events"]) == 1
        assert float(hass.states.get(f"sensor.{DOMAIN}_total_price").state) == 2.22394


async def regulatory_review(hass, entry):
    """Projde stejný formulář jako uživatel a zvolí distribuční území z faktury."""
    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    result = await flows.async_configure(result["flow_id"], {"next_step_id": "regulatory_prices"})
    return await flows.async_configure(result["flow_id"], {"operator": "ČEZ"})


async def test_regulated_midnight_and_return_to_custom_rates(hass, freezer):
    """Předem schválené změny zůstávají uložené a přepnou se v českém čase."""
    entry = await setup_pricing(hass, freezer, fixed=False, at="2026-12-31T22:59:30Z")
    result = await regulatory_review(hass, entry)
    assert result["step_id"] == "regulatory_review"
    assert "733.26" in result["description_placeholders"]["changes"]
    record = await hass.config_entries.options.async_configure(result["flow_id"], {"action": "apply"})
    assert record["type"] == "create_entry"
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.billing.strategy.settings(datetime.now(UTC))["distribution_nt"] == 0.14097

    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass, datetime.now(UTC))
    await hass.async_block_till_done()
    assert entry.runtime_data.billing.strategy.settings(datetime.now(UTC))["distribution_nt"] == 0.16615
    assert hass.states.get(f"sensor.{DOMAIN}_total_price").attributes["rates"]["system_services"] == 0.14694
    result = await regulatory_review(hass, entry)
    assert "Návrat k vlastnímu ceníku obnoví" in result["description_placeholders"]["changes"]
    await hass.config_entries.options.async_configure(result["flow_id"], {"action": "restore"})
    await hass.async_block_till_done()
    strategy = entry.runtime_data.billing.strategy
    assert strategy.settings(datetime.now(UTC))["distribution_nt"] == 0.14097
    assert strategy.settings(datetime.now(UTC) - timedelta(seconds=1))["distribution_nt"] == 0.16615


async def test_regulated_postpone_conflict_and_late_review(hass, freezer):
    """Při souběhu se znovu ukáže náhled. Odklad nemění účinné ceny."""
    entry = await setup_pricing(hass, freezer, fixed=False, at="2027-01-03T08:00:00Z")
    bill = json.dumps([{
        "start": "2026-01-01", "end": "2026-12-31", "energy_kwh": 4000,
        "vt_kwh": 1000, "nt_kwh": 3000, "cost": 22000,
    }])
    hass.config_entries.async_update_entry(entry, options={**entry.options, "settled_bills": bill})
    await hass.async_block_till_done()
    result = await regulatory_review(hass, entry)
    assert "+791.24 Kč" in result["description_placeholders"]["changes"]
    other = await regulatory_review(hass, entry)
    flows = hass.config_entries.options
    await flows.async_configure(other["flow_id"], {"action": "later"})
    await hass.async_block_till_done()
    retry = await flows.async_configure(result["flow_id"], {"action": "apply_from_start"})
    assert retry["errors"] == {"base": "regulatory_preview_changed"}
    assert not entry.options.get("regulatory_events")
    assert list(entry.options["regulatory_choices"].values()) == [{"action": "later", "until": "2027-01-10"}]
    await flows.async_configure(retry["flow_id"], {"action": "keep"})
    await hass.async_block_till_done()
    assert not entry.options.get("regulatory_events")
    result = await regulatory_review(hass, entry)
    await flows.async_configure(result["flow_id"], {"action": "apply_from_start"})
    await hass.async_block_till_done()
    assert entry.options["regulatory_events"][0]["starts_at"] == "2026-12-31T23:00:00+00:00"
    assert entry.options["settled_bills"] == bill


async def test_trial_options_offer_d57d_weight_and_price(hass, freezer):
    """Cena v senzoru a v časové ose vychází ze stejného obchodního výpočtu."""
    entry = await setup_pricing(hass, freezer, fixed=False)
    flows = hass.config_entries.options
    result = await flows.async_init(entry.entry_id)
    result = await flows.async_configure(result["flow_id"], {"next_step_id": "trial_prices"})
    assert result["description_placeholders"]["rate"] == "D57d"
    invalid = await flows.async_configure(
        result["flow_id"], {"percentage_product": "trial", "trial_weight_vt": 101.0}
    )
    assert invalid["errors"] == {"trial_weight_vt": "invalid_trial_weight"}
    await flows.async_configure(
        result["flow_id"], {"percentage_product": "trial", "trial_weight_vt": 14.0}
    )
    await hass.async_block_till_done()
    assert float(hass.states.get(f"sensor.{DOMAIN}_total_price").state) == 1.90804
