"""Akce pro stejný backfill jako tlačítko, s ověřenou instancí a rozsahem."""

from datetime import date

import voluptuous as vol
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN


def register_services(hass):
    """Jedna registrace služby; runtime se hledá při každém volání.

    Bez entry_id lze vybrat pouze jedinou načtenou účetní instanci.
    Datum je v místním kalendáři, obě hranice včetně dne. Chybný rozsah
    se odmítá před spuštěním; úspěšné přijetí není dokončení backfillu.
    """

    def settlement(call):
        entries = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if not call.data.get("entry_id") or e.entry_id == call.data["entry_id"]
        ]
        if len(entries) != 1:
            raise ServiceValidationError("Select exactly one Accounting entry")
        runtime = getattr(entries[0], "runtime_data", None)
        obj = runtime.billing.settlement if runtime and runtime.billing else None
        if obj is None:
            raise ServiceValidationError("Selected Accounting entry is not loaded")
        return obj

    async def backfill(call):
        obj = settlement(call)
        try:
            start = (
                date.fromisoformat(call.data["start"])
                if call.data.get("start")
                else None
            )
            end = date.fromisoformat(call.data["end"]) if call.data.get("end") else None
        except (ValueError, TypeError):
            raise ServiceValidationError("Use ISO calendar dates YYYY-MM-DD") from None
        obj.async_start_history_backfill(start=start, end=end)

    hass.services.async_register(
        DOMAIN,
        "backfill_accounting",
        backfill,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Optional("start"): str,
                vol.Optional("end"): str,
            }
        ),
    )

    async def import_hdo(call):
        obj = settlement(call)
        try:
            start = date.fromisoformat(call.data["start"])
            end = date.fromisoformat(call.data["end"])
        except ValueError as err:
            raise ServiceValidationError("Použijte místní data ve formátu YYYY-MM-DD") from err
        await obj.async_import_historical_hdo(
            source_entity=call.data["source_entity"], reference=call.data["reference"],
            snapshots=call.data["snapshots"], start=start, end=end,
        )

    # Import mění důvěryhodné účetní podklady. Smí jej volat jen správce HA.
    async_register_admin_service(
        hass, DOMAIN, "import_historical_hdo", import_hdo,
        vol.Schema({
            vol.Optional("entry_id"): str,
            vol.Required("source_entity"): str,
            vol.Required("reference"): str,
            vol.Required("start"): str,
            vol.Required("end"): str,
            vol.Required("snapshots"): [dict],
        }),
    )
