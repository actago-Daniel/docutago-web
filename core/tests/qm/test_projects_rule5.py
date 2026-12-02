from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_authority_notification_task


class ProjectsRule5Tests(unittest.TestCase):
    def test_completed_task_with_any_team_is_green(self):
        result = evaluate_authority_notification_task(
            ({
                "name": "Neumeldung des DSB bei der Aufsichtsbehörde",
                "completed": True,
                "completed_time": "08-04-2026",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"123": "Backoffice"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 20),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 4))

    def test_completed_task_without_team_does_not_count(self):
        result = evaluate_authority_notification_task(
            ({
                "name": "Neumeldung des DSB bei der Aufsichtsbehörde",
                "completed": True,
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 18),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)
        self.assertIn("keinem Team", result.notes[0])

    def test_not_associated_is_not_a_team_assignment(self):
        result = evaluate_authority_notification_task(
            ({
                "name": "Neumeldung des DSB bei der Aufsichtsbehörde",
                "completed": True,
                "GROUP_NAME": {
                    "ASSOCIATED_TEAMS": {"0": "Not associated"},
                    "IS_TEAM_UNASSIGNED": True,
                },
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 18),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)
        self.assertIn("keinem Team", result.notes[0])

    def test_open_task_does_not_count(self):
        result = evaluate_authority_notification_task(
            ({
                "name": "Neumeldung des DSB bei der Aufsichtsbehörde",
                "completed": False,
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"123": "Backoffice"}},
            },),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 18),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)
        self.assertIn("noch nicht erledigt", result.notes[0])


if __name__ == "__main__":
    unittest.main()
