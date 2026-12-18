"""Run with: python -m unittest discover tests   (standard library only, no network, no credentials)."""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import claude_pace
import claude_spend


def at(day, hour=12):
    return datetime(2026, 12, day, hour).astimezone()


class PaceTests(unittest.TestCase):
    def test_no_projection_in_first_two_days(self):
        self.assertIsNone(claude_pace.pace(10, 800, at(2))["proj"])

    def test_under_pace(self):
        p = claude_pace.pace(80, 800, at(16))
        self.assertEqual(p["verdict"], "under")
        self.assertIsNone(p["hit"])

    def test_on_pace(self):
        p = claude_pace.pace(400, 800, at(16))  # half the month gone, projected to land right on the limit
        self.assertEqual(p["verdict"], "at")

    def test_over_pace_reports_limit_date(self):
        p = claude_pace.pace(700, 800, at(20))
        self.assertEqual(p["verdict"], "over")
        self.assertEqual(p["hit"].month, 12)

    def test_no_limit_or_no_spend(self):
        self.assertIsNone(claude_pace.pace(0, 800, at(16))["proj"])
        self.assertIsNone(claude_pace.pace(50, 0, at(16))["proj"])


class ParseUsageTests(unittest.TestCase):
    def test_spend_block(self):
        d = {"spend": {"used": {"amount_minor": 12345, "exponent": 2, "currency": "USD"},
                       "limit": {"amount_minor": 50000, "exponent": 2, "currency": "USD"}},
             "meter": {"warning": 70.0, "critical": 95.0}}
        r = claude_spend.parse_usage(d)
        self.assertAlmostEqual(r["used"], 123.45)
        self.assertEqual(r["limit"], 500.0)
        self.assertAlmostEqual(r["pct"], 24.69, places=2)
        self.assertEqual((r["warn"], r["crit"]), (70.0, 95.0))

    def test_falls_back_to_extra_usage(self):
        r = claude_spend.parse_usage({"extra_usage": {"used_credits": 2000, "monthly_limit": 10000, "utilization": 20.0}})
        self.assertEqual((r["used"], r["limit"], r["pct"]), (20.0, 100.0, 20.0))
        self.assertEqual((r["warn"], r["crit"]), (75.0, 90.0))

    def test_no_limit_gives_none(self):
        self.assertIsNone(claude_spend.parse_usage({}))
        self.assertIsNone(claude_spend.parse_usage({"extra_usage": {"is_enabled": False, "monthly_limit": None}}))


if __name__ == "__main__":
    unittest.main()
