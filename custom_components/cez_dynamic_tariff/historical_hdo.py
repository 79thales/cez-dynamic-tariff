"""Ověření a přenos místních hranic původního historického HDO."""

from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from itertools import pairwise

from .pricing import HdoInterval, parse_hdo_schedule

DAY = timedelta(days=1)
SAMPLE_SIZE = 14
# Čtrnáct víkendů po jednotlivých dnech, rezerva pro svátky a počátek snímku.
HDO_LOOKBACK = timedelta(days=70)


def bounds(day, tz):
    """Místní den vyjádřený v UTC, včetně dnů s 23 nebo 25 hodinami."""
    return tuple(datetime.combine(d, time.min, tz).astimezone(UTC) for d in (day, day + DAY))


def index_schedules(schedules, tz):
    """Rozděl časové úseky do místních dnů jednou pro celou dávku."""
    days = defaultdict(list)
    for revision, rows in schedules:
        for row in rows:
            start = row.start.astimezone(tz).date()
            end = row.end.astimezone(tz).date()
            while start <= end:
                left, right = bounds(start, tz)
                lower, upper = max(left, row.start), min(right, row.end)
                if lower < upper:
                    days[start].append((lower, upper, revision, row.tariff))
                start += DAY
    return days


def reconcile(rows):
    """Po částech vyber nejnovější revizi. Rozpor téže revize je nedoložený."""
    intervals = []
    for left, right in pairwise(sorted({point for row in rows for point in row[:2]})):
        overlapping = [(rev, tariff) for start, end, rev, tariff in rows if start <= left < end]
        if not overlapping:
            continue
        newest = max(rev for rev, _ in overlapping)
        tariffs = {tariff for rev, tariff in overlapping if rev == newest}
        if len(tariffs) != 1:
            return [], True
        tariff = tariffs.pop()
        if intervals and intervals[-1].tariff == tariff and intervals[-1].end == left:
            left = intervals.pop().start
        intervals.append(HdoInterval(left, right, tariff))
    return intervals, False


def holes(intervals, left, right):
    """Vrať mezery v seřazených nepřekrývajících se intervalech [od, do)."""
    edges = [left, *(edge for row in intervals for edge in (row.start, row.end)), right]
    return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if a < b]


def infer_schedule(day, tz, days, known, is_holiday, *, source_ok, target_conflict=False, other_days=()):
    """Z 14 bezprostředních kandidátů přenes pouze doložené hranice VT/NT."""
    dates = []
    report = {"date": day.isoformat(), "dates": [], "complete": 0, "reason": None}

    def reject(reason):
        report["reason"] = reason
        return [], report

    if is_holiday(day):
        return reject("holiday_target")
    weekend = day.weekday() >= 5
    cursor = day
    while len(dates) < SAMPLE_SIZE:
        cursor -= DAY
        if (cursor.weekday() >= 5) == weekend and not is_holiday(cursor):
            dates.append(cursor)
    report["dates"] = [d.isoformat() for d in dates]
    if target_conflict:
        return reject("target_schedule_conflict")
    if not source_ok or any(dates[-1] <= d <= day for d in other_days):
        return reject("source_unverified_or_changed")
    left, right = bounds(day, tz)
    # Přenos vynecháme pro celý den změny času: místní hranice mohou mít
    # dvě UTC reprezentace nebo žádnou. Doložený rozvrh se ocení dále v UTC.
    if right - left != DAY:
        return reject("clock_change")
    patterns = []
    for candidate in dates:
        start, end = bounds(candidate, tz)
        intervals, conflict = reconcile(days.get(candidate, ()))
        if conflict:
            return reject("schedule_conflict")
        if end - start == DAY and not holes(intervals, start, end):
            patterns.append(tuple((r.start - start, r.tariff) for r in intervals))
    report["complete"] = len(patterns)
    if len(patterns) != SAMPLE_SIZE:
        return reject("incomplete_samples")
    if any(pattern != patterns[0] for pattern in patterns):
        return reject("different_samples")
    edges = [left + offset for offset, _ in patterns[0]] + [right]
    template = [HdoInterval(a, b, tariff) for (a, b), (_, tariff) in zip(pairwise(edges), patterns[0])]
    report["template"] = [
        {"time": r.start.astimezone(tz).time().isoformat(), "tariff": r.tariff}
        for r in template
    ]
    if any(r.start < k.end and k.start < r.end and r.tariff != k.tariff for r in template for k in known):
        return reject("target_conflict")
    report["reason"] = "inferred"
    return [
        HdoInterval(max(a, r.start), min(b, r.end), r.tariff)
        for a, b in holes(known, left, right)
        for r in template
        if r.start < b and a < r.end
    ], report


def prepare_original_schedules(snapshots, first, last, now):
    """Ověř původní revize a ořízni je na zadané uzavřené místní dny.

    Historická revize používá totéž pravidlo platnosti a koncovou
    sekundu jako Recorder. Časy musí mít offset kvůli opakované hodině.
    """
    if not 1 <= len(snapshots) <= 1000:
        raise ValueError("Předejte 1 až 1000 původních snímků HDO")
    if first > last or last >= now.date() or (last - first).days > 1096:
        raise ValueError("Import vyžaduje uzavřené místní dny v rozsahu nejvýše tří let")
    left, _ = bounds(first, now.tzinfo)
    _, right = bounds(last, now.tzinfo)
    prepared = []
    for item in snapshots:
        try:
            updated = datetime.fromisoformat(item["last_update"])
            schedule = item["schedule"]
            if (
                updated.utcoffset() is None or updated > now or not 1 <= len(schedule) <= 200
                or any(datetime.fromisoformat(row[key]).utcoffset() is None
                       for row in schedule for key in ("start", "end"))
            ):
                raise ValueError
            rows = parse_hdo_schedule(schedule, now.tzinfo, updated + timedelta(days=6))
        except (KeyError, OverflowError, TypeError, ValueError) as err:
            raise ValueError("Neplatné datum nebo rozvrh v původním snímku HDO") from err
        if not rows:
            raise ValueError("Neplatný nebo prázdný původní rozvrh HDO")
        clipped = [HdoInterval(max(r.start, left), min(r.end, right), r.tariff)
                   for r in rows if r.start < right and left < r.end]
        if clipped:
            prepared.append((updated, clipped))
    if not prepared:
        raise ValueError("Snímky nepokrývají žádný okamžik požadovaných dnů")
    return prepared
