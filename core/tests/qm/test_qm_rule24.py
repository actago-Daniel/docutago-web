from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_advisor_change_meeting


class AdvisorChangeRuleTests(unittest.TestCase):
    def test_matching_meeting_after_takeover_is_green(self):
        result = evaluate_advisor_change_meeting(
            ({"Event_Title": "Kennenlerntermin", "Start_DateTime": "2026-08-04"},),
            takeover_date="2026-08-01",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_missing_meeting_escalates_after_20_workdays(self):
        result = evaluate_advisor_change_meeting(
            (), takeover_date="2026-07-01", today=date(2026, 8, 5)
        )
        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)

    def test_meeting_before_takeover_does_not_count(self):
        result = evaluate_advisor_change_meeting(
            ({"Event_Title": "Beraterwechsel", "Start_DateTime": "2026-07-01"},),
            takeover_date="2026-07-16",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)


if __name__ == "__main__":
    unittest.main()
