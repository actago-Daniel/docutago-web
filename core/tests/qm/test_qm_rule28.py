from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_lsi_seal


class LsiSealRuleTests(unittest.TestCase):
    def test_both_lsi_fields_are_green(self):
        result = evaluate_lsi_seal(
            granted_at="2026-08-01",
            valid_until="2027-08-01",
            closing_date="2026-07-01",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_missing_field_after_16_workdays_is_orange(self):
        result = evaluate_lsi_seal(
            granted_at="2026-08-01",
            valid_until=None,
            closing_date="2026-07-14",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_missing_fields_after_41_workdays_escalates(self):
        result = evaluate_lsi_seal(
            closing_date="2026-06-01", today=date(2026, 8, 5)
        )
        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)


if __name__ == "__main__":
    unittest.main()
