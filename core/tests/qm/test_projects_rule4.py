from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_webcheck_task


class ProjectsRule4Tests(unittest.TestCase):
    def test_completed_webcheck_for_team_webcheck_is_green(self):
        result = evaluate_webcheck_task(
            ({
                "name": "Web-Check durchführen",
                "completed": True,
                "completed_time": "08-04-2026",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"123": "Team Web-Check"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 20),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 4))

    def test_completed_webcheck_for_backoffice_is_green(self):
        result = evaluate_webcheck_task(
            ({
                "name": "web-check durchführen",
                "percent_complete": "100",
                "completed_time": "08-04-2026",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"456": "Backoffice"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 20),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_completed_task_for_wrong_team_uses_deadline_traffic_light(self):
        result = evaluate_webcheck_task(
            ({
                "name": "Web-Check durchführen",
                "completed": True,
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"789": "Beratung"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 25),
        )
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertIn("keinem zulässigen Team", result.notes[0])

    def test_open_task_does_not_count(self):
        result = evaluate_webcheck_task(
            ({
                "name": "Web-Check durchführen",
                "completed": False,
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"123": "Team Web-Check"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 18),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)
        self.assertIn("noch nicht erledigt", result.notes[0])


if __name__ == "__main__":
    unittest.main()
