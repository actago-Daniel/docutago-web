from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_regular_document_review


class ProjectsRule19Tests(unittest.TestCase):
    def test_recent_completed_backoffice_review_is_green(self):
        result = evaluate_regular_document_review(
            ({
                "name": "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            product="DSB",
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 4))

    def test_review_older_than_500_workdays_is_red(self):
        result = evaluate_regular_document_review(
            ({
                "name": "Review ISEC-Dokumente (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_time": "2024-08-01",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            product="ISB",
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertGreater(result.workdays_since_contact, 500)

    def test_completed_date_variant_is_used_as_review_date(self):
        result = evaluate_regular_document_review(
            ({
                "name": "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_date": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            product="DSB",
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.reference_date, date(2026, 8, 4))
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_review_without_backoffice_assignment_is_not_evaluable(self):
        result = evaluate_regular_document_review(
            ({
                "name": "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Beratung"}},
            },),
            product="DSB",
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("Backoffice", result.notes[0])

    def test_dsms_review_does_not_count_for_isb_project(self):
        result = evaluate_regular_document_review(
            ({
                "name": "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)",
                "completed": True,
                "completed_time": "2026-08-04",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
            },),
            product="ISB",
            project_id="123456789",
            today=date(2026, 8, 5),
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("Review ISEC-Dokumente", result.notes[0])


if __name__ == "__main__":
    unittest.main()
