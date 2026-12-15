"""Regrese měsíčních součtů, přesunu času a volby ceny bez závislosti na HA."""

import importlib.util
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

spec = importlib.util.spec_from_file_location(
    "insights", Path(__file__).parents[1] / "custom_components/cez_dynamic_tariff/accounting_insights.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
TZ = ZoneInfo("Europe/Prague")


class InsightsTests(unittest.TestCase):
    def setUp(self):
        # Poslední neděle v říjnu má dvě různá časová razítka pro 02:00.
        self.start = date(2026, 10, 1)
        self.end = date(2026, 10, 31)
        self.daily = {
            self.start + timedelta(days=i): {
                "hours": 25 if i == 24 else 24, "kwh": i+1, "variable": 2 if i else 5,
                "unpriced": 0,
            } for i in range(31)
        }

    def days(self, estimates=None):
        return m.closed_days(self.start, self.end, self.daily, estimates or {}, TZ, lambda day: 1)

    def test_calendar_and_statistic_coverage(self):
        stamp = datetime(2026, 10, 1, tzinfo=TZ).timestamp()
        rows = [{"start": stamp+i*3600, "change": 2} for i in range(745)]
        report = m.monthly_reports(self.days(), self.daily, rows, rows[:-1], TZ)["2026-10"]
        self.assertEqual(report["calendar"], "V"*31)
        self.assertEqual(report["income"], 1490)
        self.assertEqual(report["fixed"], 31)
        self.assertIsNone(report["savings"])

    def test_fallback_when_day_missing_estimated_or_unpriced(self):
        self.daily.pop(self.start)
        self.daily[self.start+timedelta(days=1)]["unpriced"] = 1
        days = self.days({"2026-10-03": {}})
        report = m.monthly_reports(days, self.daily, [], [], TZ)["2026-10"]
        self.assertTrue(report["calendar"].startswith("MCO"))
        self.assertIsNone(report["variable"])
        self.assertIsNone(m.price_sample(days, self.daily, date(2026, 10, 31), self.start))

    def test_weighting_and_revision(self):
        today = self.start + timedelta(days=28)
        days = self.days()
        sample = m.price_sample(days, self.daily, today, self.start)
        self.assertAlmostEqual(sample["price"], 59/sum(range(1,29)))
        self.assertEqual(len(sample["weeks"]), 4)
        self.assertIsNone(m.price_sample(days, self.daily, today, self.start+timedelta(days=1)))
        for i in range(7):
            self.daily[self.start+timedelta(days=i)]["kwh"] = 0
        self.assertIsNone(m.price_sample(days, self.daily, today, self.start))
