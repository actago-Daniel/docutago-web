from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_initial_effort_task


class ProjectsRule7Tests(unittest.TestCase):
    def test_completed_initial_effort_is_green_without_team(self):
        result = evaluate_initial_effort_task(
            ({"name": "Erstaufwand abgeschlossen", "completed": True},),
            project_id="123456789",
            today=date(2026, 8, 20),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_open_initial_effort_uses_gap_completion_as_deadline_start(self):
        result = evaluate_initial_effort_task(
            (
                {"name": "Erstaufwand abgeschlossen", "completed": False},
                {
                    "name": "GAP-Analyse durchführen",
                    "completed": True,
                    "completed_time": "06-01-2026",
                },
            ),
            project_id="123456789",
            today=date(2026, 7, 15),
        )
        self.assertEqual(result.reference_date, date(2026, 6, 1))
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_open_initial_effort_without_gap_completion_is_not_evaluable(self):
        result = evaluate_initial_effort_task(
            ({"name": "Erstaufwand abgeschlossen", "completed": False},),
            project_id="123456789",
            today=date(2026, 8, 20),
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("GAP-Analyse", result.notes[0])


if __name__ == "__main__":
    unittest.main()
