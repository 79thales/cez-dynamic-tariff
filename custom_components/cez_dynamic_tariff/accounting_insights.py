"""Odvozené podklady přehledu. Výpočet nikdy nemění archiv ani zálohy."""

from calendar import monthrange
from datetime import datetime, time, timedelta
from math import isfinite


def closed_days(first, last, daily, estimates, tz, fee_at):
    """Rozlišit chybějící den, odhad a přesný výpočet v místním čase.

    Začínáme až za kontrolním odečtem. Souhrnnou fakturu nelze rozdělit na
    skutečné dny. Při změně času má den 23 či 25 hodin. Chybějící cenu ani
    nezjištěnou stálou platbu nesmíme zaměnit za nulu. Jednotky jsou kWh a Kč.
    """
    result = {}
    day = first
    while day <= last:
        row = daily.get(day)
        following = day + timedelta(days=1)
        hours = (datetime.combine(following, time.min, tz).timestamp()
                 - datetime.combine(day, time.min, tz).timestamp()) / 3600
        fee = fee_at(day)
        status = "missing"
        if row and row["hours"] == hours and all(
            isfinite(row[key]) for key in ("variable", "kwh", "unpriced")
        ):
            if fee is None or row["unpriced"] > 1e-6:
                status = "unpriced"
            elif day.isoformat() in estimates:
                status = "estimated"
            else:
                status = "exact"
        result[day] = (status, fee)
        day = following
    return result


def price_sample(days, daily, today, valid_from):
    """Čtyři celé týdny před dneškem, každý s kladným součtem kWh.

    Cena je podíl součtu proměnných Kč a kWh, nikoli průměr denních cen.
    Týdenní ceny slouží pouze ke scénářům. Jediná mezera nebo novější
    ceník zneplatní vzorek. Stálé platby se účtují odděleně.
    """
    first = today - timedelta(days=28)
    if not valid_from or valid_from > first:
        return None
    costs = energy = 0.0
    weeks = []
    for week in range(4):
        amount = kwh = 0.0
        for offset in range(7):
            day = first + timedelta(days=week * 7 + offset)
            if day not in days or days[day][0] != "exact":
                return None
            kwh += daily[day]["kwh"]
            amount += daily[day]["variable"]
        if kwh <= 0 or amount < 0:
            return None
        weeks.append(amount / kwh)
        energy += kwh
        costs += amount
    return {"price": costs / energy, "weeks": weeks, "kwh": energy}


def monthly_reports(days, daily, revenue, savings, tz):
    """Měsíční součty jen za uzavřené dny po odečtu, bez dnešního torza.

    Kalendář kóduje jeden znak na den. Úspory a příjem EDC jsou nezávislé
    hodinové statistiky v Kč. Neúplný proud zůstane neznámý. U části měsíce
    vracíme skutečné hranice pro kontrolu shodného rozsahu na faktuře.
    """
    months = {}
    for day, (status, fee) in days.items():
        key = day.isoformat()[:7]
        item = months.setdefault(key, {
            "first": day.day, "calendar": "", "kwh": 0.0, "variable": 0.0,
            "fixed": 0.0, "savings": None, "income": None,
        })
        item["calendar"] += {"exact": "V", "estimated": "O", "unpriced": "C", "missing": "M"}[status]
        if status == "exact":
            item["kwh"] += daily[day]["kwh"]
            item["variable"] += daily[day]["variable"]
            item["fixed"] += fee
        item["last"] = day.day
        item["full"] = item["first"] == 1 and day.day == monthrange(day.year, day.month)[1]
    for item in months.values():
        if set(item["calendar"]) != {"V"}:
            item.update(kwh=None, variable=None, fixed=None)
    for name, rows in (("income", revenue), ("savings", savings)):
        totals = {}
        for row in rows:
            stamp = row["start"]
            day = datetime.fromtimestamp(stamp, tz).date()
            value = row.get("change")
            if day in days and value is not None and isfinite(value):
                totals.setdefault(day.isoformat()[:7], {})[stamp] = value
        for key, values in totals.items():
            item = months[key]
            start = datetime.fromisoformat(f"{key}-{item['first']:02d}").replace(tzinfo=tz)
            end = start + timedelta(days=len(item["calendar"]))
            if (item["kwh"] is not None
                    and len(values) * 3600 == end.timestamp() - start.timestamp()):
                item[name] = sum(values.values())
    return months
