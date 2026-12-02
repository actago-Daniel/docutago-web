from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.qm.criteria import TrafficLight, evaluate_customer_inquiries


class ProjectsRule21Tests(unittest.TestCase):
    NOW = datetime(2026, 8, 5, 12, 0, tzinfo=timezone.utc)

    def evaluate(self, *tasks):
        return evaluate_customer_inquiries(
            tasks,
            project_id="123456789",
            now=self.NOW,
        )

    def test_no_open_inquiries_is_green(self):
        result = self.evaluate()
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_open_unassigned_inquiry_after_26_hours_is_orange(self):
        result = self.evaluate({
            "name": "Rückfrage Kunde",
            "status": {"name": "in Arbeit"},
            "created_time": "2026-08-04T10:00:00+00:00",
            "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
        })
        self.assertEqual(result.workdays_since_contact, 26)
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_open_inquiry_after_49_hours_is_red(self):
        result = self.evaluate({
            "name": "Rückfrage Kunde",
            "status": {"name": "Zur Überprüfung Berater"},
            "created_time": "2026-08-03T11:00:00+00:00",
            "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
        })
        self.assertEqual(result.traffic_light, TrafficLight.RED)

    def test_assigned_task_is_not_a_customer_inquiry(self):
        result = self.evaluate({
            "name": "Rückfrage Kunde",
            "status": {"name": "in Arbeit"},
            "created_time": "2026-08-01T12:00:00+00:00",
            "GROUP_NAME": {"ASSOCIATED_TEAMS": {"1": "Backoffice"}},
        })
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)


    def test_template_tasks_are_ignored(self):
        """#36346: Muster- und Platzhalteraufgaben zählen nicht als Kundenanfrage."""
        for title in (
            "Musteraufgabe",
            "Musteraufgabe Kundenanfrage",
            "Muster-Aufgabe MS365 DSFA",
            "Muster Aufgabe",
            "Muster–Aufgabe Datenschutz",
            "Hier sollten deine Kundenanfragen stehen",
            "hier  sollten deine Kundenanfragen stehen!",
            "Hier sollten deine Mandantenanfragen stehen",
            "Hier sollten Ihre Anfragen stehen",
        ):
            with self.subTest(title=title):
                result = self.evaluate({
                    "name": title,
                    "status": {"name": "in Arbeit"},
                    "created_time": "2026-08-01T12:00:00+00:00",
                    "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
                })
                self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_real_inquiry_next_to_template_still_counts(self):
        result = self.evaluate(
            {
                "name": "Musteraufgabe",
                "status": {"name": "in Arbeit"},
                "created_time": "2026-08-01T12:00:00+00:00",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
            },
            {
                "name": "Anfrage Bürgermeister zu Videoüberwachung",
                "status": {"name": "in Arbeit"},
                "created_time": "2026-08-03T11:00:00+00:00",
                "GROUP_NAME": {"ASSOCIATED_TEAMS": {}},
            },
        )
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertNotIn("Musteraufgabe", " ".join(result.notes))

if __name__ == "__main__":
    unittest.main()
