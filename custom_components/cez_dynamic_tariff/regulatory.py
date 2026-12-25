"""Časová účinnost a porovnání regulovaných cen pro nízké napětí.

Výměry se dodávají s integrací. Volba uživatele ukládá kopii schválených
částek, aby nová verze souboru nemohla zpětně změnit účtování.
"""

import json
from datetime import UTC, date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")
RATE_FIELDS = {
    "distribution_vt": ("Distribuce VT", "Kč/kWh", 5),
    "distribution_nt": ("Distribuce NT", "Kč/kWh", 5),
    "system_services": ("Systémové služby", "Kč/kWh", 5),
    "poze_kwh": ("POZE", "Kč/kWh", 5),
    "breaker_monthly": ("Jistič", "Kč/měsíc", 2),
    "infrastructure_monthly": ("Nesíťová infrastruktura", "Kč/měsíc", 2),
}
IDENTITY_KEYS = ("distribution_rate", "breaker_phases", "breaker_amperes")
DISTRIBUTORS = {
    "ČEZ": "ČEZ Distribuce",
    "EG.D": "EG.D",
    "PRE": "PREdistribuce",
    "UCED": "UCED (území podle výměru)",
    "SV": "SV servisní (území podle výměru)",
    "other": "Jiné nebo neurčené území",
}


def load_periods():
    """Načte zabalený soubor. Volající v HA používá executor kvůli čtení disku."""
    return json.loads(Path(__file__).with_name("regulatory_rates.json").read_text(encoding="utf-8"))


def offer_period(periods, today):
    """Od prosince upřednostni leden. V roce nabídni i nejnovější změnový výměr."""
    target = date(today.year + 1, 1, 1) if today.month == 12 else today
    applicable = [
        row for row in periods
        if row["valid_from"] <= target.isoformat() <= row["valid_through"]
    ]
    if applicable:
        return target, max(applicable, key=lambda row: row["valid_from"])
    return target, None


def midnight(day):
    """Výměr nabývá účinnosti místní půlnocí v ČR, i na HA s jiným časem."""
    return datetime.combine(day, time.min, PRAGUE).astimezone(UTC)


def identity(values, distributor):
    """Totožnost profilu zahrnuje sazbu, počet fází a proud jednoho pólu."""
    rate, phases, amperes = (values.get(k) for k in IDENTITY_KEYS)
    try:
        if not isinstance(rate, str):
            return None
        rate = rate.strip().upper()
        phase = Decimal(str(phases))
        amps = Decimal(str(amperes))
        if not amps.is_finite() or amps <= 0 or phase not in (1, 3):
            return None
        return [distributor, rate, int(phase), float(amps)]
    except (InvalidOperation, ValueError, OverflowError):
        return None


def build_offer(period, values, distributor):
    """Převod zdrojové ceny bez DPH na haléře a Kč/kWh nebo Kč/měsíc.

    U jednosazby se cena VT používá i pro vstup NT, protože výměr uvádí
    jedinou cenu distribuce. C60d a případná nenulová platba POZE podle
    jističe vyžadují zvláštní výpočet a zůstávají k ruční kontrole.
    """
    match = identity(values, distributor)
    if not match or not period:
        return None
    _, source_rate, phases, amperes = match
    source_rate = source_rate[:-1] + source_rate[-1:].lower()
    target = period["transitions"].get(source_rate, source_rate)
    row = period["distributors"].get(distributor, {}).get(target)
    common = period["common"]
    if row is None or Decimal(common["poze_amp_monthly"]) != 0:
        return None
    bounds = period["breaker_bounds_3"]
    if phases == 3 and amperes <= bounds[-1]:
        position = next(i for i, bound in enumerate(bounds) if amperes <= bound)
        breaker = Decimal(row["breaker_monthly"][position])
    elif phases == 1 and amperes <= 25:
        breaker = Decimal(row["breaker_monthly"][0])
    else:
        breaker = Decimal(row["breaker_amp_monthly"][str(phases)]) * Decimal(str(amperes))
    vat = 1 + Decimal(period["vat_percent"]) / 100

    def gross(amount, energy=False):
        result = (Decimal(amount) * vat).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return float(result / (1000 if energy else 1))

    vt, nt = row["distribution_mwh"]
    return {
        "id": period["id"],
        "valid_from": period["valid_from"],
        "valid_through": period["valid_through"],
        "source": period["source"],
        "common_source": period["common_source"],
        "identity": match,
        "rate": target,
        "rates": {
            "distribution_vt": gross(vt, True),
            "distribution_nt": gross(nt if nt is not None else vt, True),
            "system_services": gross(common["system_services_mwh"], True),
            "poze_kwh": 0.0,
            "breaker_monthly": gross(breaker),
            "infrastructure_monthly": gross(common["infrastructure_monthly"]),
        },
    }


def active_row(options, values, when, *, fixed=None):
    """Vybere poslední záznam pro profil v čase dodávky, i po restartu.

    Prázdné sazby v posledním záznamu znamenají návrat ke smluvnímu ceníku.
    Převod sazby uznává původní i cílové označení. ČEZ PDF má ověřené území.
    """
    operator = "ČEZ" if fixed else (
        values.get("distribution_operator") or options.get("distribution_operator", "")
    )
    match = identity(fixed or values, operator)
    if not match:
        return None
    for row in sorted(options.get("regulatory_events", ()), key=lambda r: r["starts_at"], reverse=True):
        if datetime.fromisoformat(row["starts_at"]) > when:
            continue
        area, original, phases, amps = row["identity"]
        if (match[0] == area and match[1] in (original, row["rate"].upper())
                and match[2:] == [phases, amps]):
            return row
    return None


def apply_rates(options, values, when, *, fixed=None):
    """Překryje jedině ověřené regulované složky a zobrazovanou sazbu."""
    row = active_row(options, values, when, fixed=fixed)
    if not row or not row["rates"]:
        return values
    return {**values, **row["rates"], "distribution_rate": row["rate"]}


def regulation_edges(options):
    """Okamžiky pro členění odečtu, stálých plateb a účetní historie."""
    return [datetime.fromisoformat(row["starts_at"]) for row in options.get("regulatory_events", ())]


def offer_key(period, values, distributor, target):
    """Rozliší odběr, období a revizi pro odklad a odmítnutí nabídky."""
    return json.dumps(
        [period["id"] if period else target.year, identity(values, distributor)],
        ensure_ascii=False,
    )
