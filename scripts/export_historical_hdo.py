"""Export original HDO snapshots from a copy of a HA Recorder SQLite database."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def action_data(database, entity, first, last, tz, reference):
    """Načti JSON atributy jednoho senzoru a vrať data pro akci v HA.

    SQLite se otevírá jen pro čtení. Hledáme i snímky pořízené před prvním
    dnem, protože zdroj zveřejňuje plán dopředu. Export vynechá totožné
    kopie stejné revize, ale zachová rozdíly pro kontrolu konfliktu v HA.
    """
    if first > last or (last - first).days > 1096:
        raise ValueError("Očekávám seřazená data v rozsahu nejvýše tří let")
    start = datetime.combine(first, time.min, tz)
    end = datetime.combine(last + timedelta(days=1), time.min, tz)
    lower = (start - timedelta(days=7)).timestamp()
    snapshots = {}
    with sqlite3.connect(database.resolve(strict=True).as_uri() + "?mode=ro", uri=True) as conn:
        rows = conn.execute(
            """SELECT a.shared_attrs
               FROM states_meta m JOIN states s USING (metadata_id)
               JOIN state_attributes a USING (attributes_id)
               WHERE m.entity_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ?
               ORDER BY s.last_updated_ts""",
            (entity, lower, end.timestamp()),
        )
        for (attrs,) in rows:
            data = json.loads(attrs)
            intervals = data.get("schedule")
            revision = data.get("last_update")
            if not isinstance(intervals, list) or not isinstance(revision, str):
                continue
            selected = [
                row for row in intervals
                if datetime.fromisoformat(row["start"]) < end
                and datetime.fromisoformat(row["end"]) > start
            ]
            if selected:
                payload = {"last_update": revision, "schedule": selected}
                snapshots.setdefault(json.dumps(payload, sort_keys=True), payload)
    if not snapshots:
        raise ValueError("Recorder neobsahuje žádný původní rozvrh pro vybrané období")
    if len(snapshots) > 1000:
        raise ValueError("Rozdělte požadované období na kratší dávky do 1000 snímků")
    return {
        "source_entity": entity, "reference": reference,
        "start": first.isoformat(), "end": last.isoformat(),
        "snapshots": list(snapshots.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--entity", required=True)
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--timezone", default="Europe/Prague")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = action_data(args.database, args.entity, args.start, args.end,
                              ZoneInfo(args.timezone), args.reference)
        # Režim x chrání existující soubor s podklady před přepsáním.
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(payload, out, ensure_ascii=False, indent=2)
            out.write("\n")
    except (KeyError, OSError, TypeError, ValueError, sqlite3.Error) as err:
        parser.exit(1, f"{err}\n")
    print(f"Exportováno snímků: {len(payload['snapshots'])}")


if __name__ == "__main__":
    main()
