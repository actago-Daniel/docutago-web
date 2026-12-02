from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_customer_offboarding


class CustomerOffboardingRuleTests(unittest.TestCase):
    TODAY = date(2026, 8, 5)

    def test_future_offboarding_meeting_is_green(self):
        result = evaluate_customer_offboarding(
            ({"Event_Title": "Offboarding-Termin", "Start_DateTime": "2026-08-20"},),
            project_end_date="2026-09-15",
            today=self.TODAY,
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_missing_meeting_under_30_workdays_is_orange(self):
        result = evaluate_customer_offboarding(
            (), project_end_date="2026-09-10", today=self.TODAY
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_missing_meeting_under_20_workdays_escalates(self):
        result = evaluate_customer_offboarding(
            (), project_end_date="2026-08-25", today=self.TODAY
        )
        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)


if __name__ == "__main__":
    unittest.main()
