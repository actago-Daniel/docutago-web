from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_regular_webcheck_review


class ProjectsRule20Tests(unittest.TestCase):
    def test_recent_completed_backoffice_review_is_green(self):
        result = evaluate_regular_webcheck_review(
            ({
                "name": "Review Web-Check und DSE",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 4))

    def test_review_with_task_creation_suffix_is_recognized(self):
        result = evaluate_regular_webcheck_review(
            ({
                "name": "Review Web-Check und DSE (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 4))

    def test_review_older_than_250_workdays_is_red(self):
        result = evaluate_regular_webcheck_review(
            ({
                "name": "Review Web-Check und DSE",
                "completed": True,
                "completed_time": "2025-08-01",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertGreater(result.workdays_since_contact, 250)

    def test_review_without_backoffice_assignment_is_not_evaluable(self):
        result = evaluate_regular_webcheck_review(
            ({
                "name": "Review Web-Check und DSE",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Beratung"}},
            },),
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("Backoffice", result.notes[0])


if __name__ == "__main__":
    unittest.main()
