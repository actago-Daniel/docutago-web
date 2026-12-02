from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_result_presentation_meeting


class ProjectsRule6Tests(unittest.TestCase):
    def test_past_result_presentation_meeting_is_green(self):
        result = evaluate_result_presentation_meeting(
            ({"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2026-08-04"},),
            (),
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_source, "Meeting")

    def test_future_meeting_does_not_count_before_it_has_taken_place(self):
        result = evaluate_result_presentation_meeting(
            ({"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2026-08-20"},),
            ({
                "name": "GAP-Analyse durchführen",
                "completed": True,
                "completed_time": "06-01-2026",
            },),
            project_id="123456789",
            today=date(2026, 7, 15),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_missing_meeting_without_gap_completion_is_not_evaluable(self):
        result = evaluate_result_presentation_meeting(
            (), (), project_id="123456789", today=date(2026, 8, 5)
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("GAP-Analyse", result.notes[0])


if __name__ == "__main__":
    unittest.main()
