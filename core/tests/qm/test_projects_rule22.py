from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_customer_follow_up_status


class ProjectsRule22Tests(unittest.TestCase):
    def evaluate(self, *tasks, today=date(2026, 8, 21)):
        return evaluate_customer_follow_up_status(
            tasks,
            project_id="123456789",
            today=today,
        )

    def test_no_follow_up_task_is_green(self):
        self.assertEqual(self.evaluate().traffic_light, TrafficLight.GREEN)

    def test_last_comment_resets_the_deadline(self):
        result = self.evaluate({
            "name": "Rückfrage zum Vertrag",
            "status": {"name": "Rückfrage an Kunde"},
            "status_changed_time": "2026-07-20T09:00:00+00:00",
            "last_comment_time": "2026-08-06T09:00:00+00:00",
        })
        self.assertEqual(result.reference_date, date(2026, 8, 6))
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_status_older_than_16_workdays_escalates(self):
        result = self.evaluate({
            "name": "Rückfrage zum Vertrag",
            "status": {"name": "Rückfrage an Kunde"},
            "status_changed_time": "2026-07-20T09:00:00+00:00",
        })
        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)

    def test_last_modified_time_is_used_when_no_status_timestamp_exists(self):
        result = self.evaluate({
            "name": "Rückfrage zum Vertrag",
            "status": {"name": "Rückfrage an Kunde"},
            "last_modified_time": "2026-08-06T09:00:00+00:00",
        })
        self.assertEqual(result.reference_date, date(2026, 8, 6))
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_missing_timestamps_is_not_evaluable(self):
        result = self.evaluate({
            "name": "Rückfrage zum Vertrag",
            "status": {"name": "Rückfrage an Kunde"},
        })
        self.assertIsNone(result.traffic_light)


if __name__ == "__main__":
    unittest.main()
