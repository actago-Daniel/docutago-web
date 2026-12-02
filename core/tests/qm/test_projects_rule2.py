from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import (
    TrafficLight,
    evaluate_kickoff_gap_task,
    select_relevant_sales_projects,
)


class ProjectsRule2Tests(unittest.TestCase):
    def test_two_completed_tasks_are_green_and_use_later_start_date(self):
        result = evaluate_kickoff_gap_task(
            (
                {
                    "name": "Kick-Off durchführen",
                    "completed": True,
                    "start_date": "08-04-2026",
                },
                {
                    "name": "GAP-Analyse durchführen",
                    "status": {"name": "Erledigt", "type": "closed"},
                    "start_date": "08-06-2026",
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 10),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_source, "Projects-Aufgaben")
        self.assertEqual(result.reference_date, date(2026, 8, 6))
        self.assertEqual(len(result.notes), 2)

    def test_only_kickoff_task_is_not_complete_evidence(self):
        result = evaluate_kickoff_gap_task(
            (
                {
                    "name": "Kick-Off durchführen",
                    "completed": True,
                    "start_date": "08-04-2026",
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 12),
        )
        self.assertNotEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertIn("GAP-Analyse durchführen", result.notes[0])

    def test_open_gap_task_does_not_count(self):
        result = evaluate_kickoff_gap_task(
            (
                {
                    "name": "Kick-Off durchführen",
                    "completed": True,
                    "start_date": "08-04-2026",
                },
                {
                    "name": "GAP-Analyse durchführen",
                    "completed": False,
                    "status": {"name": "Offen", "type": "open"},
                    "start_date": "08-06-2026",
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 12),
        )
        self.assertNotEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertIn("GAP-Analyse durchführen", result.notes[0])

    def test_title_comparison_is_case_whitespace_and_dash_tolerant(self):
        result = evaluate_kickoff_gap_task(
            (
                {
                    "name": "  KICK‑OFF   DURCHFÜHREN ",
                    "completed": True,
                    "start_date": "08-04-2026",
                },
                {
                    "name": "gap–analyse durchführen",
                    "percent_complete": 100,
                    "start_date_long": 1785974400000,
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 10),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_completed_tasks_are_green_even_without_start_dates(self):
        result = evaluate_kickoff_gap_task(
            (
                {"name": "Kick-Off durchführen", "completed": True},
                {
                    "name": "GAP-Analyse durchführen",
                    "completed": True,
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 10),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_source, "Projects-Aufgaben")
        self.assertIsNone(result.reference_date)
        self.assertEqual(result.workdays_since_contact, 0)
        self.assertTrue(all("nicht erforderlich" in note for note in result.notes))

    def test_one_available_start_date_is_used_only_as_reference(self):
        result = evaluate_kickoff_gap_task(
            (
                {"name": "Kick-Off durchführen", "completed": True},
                {
                    "name": "GAP-Analyse durchführen",
                    "completed": True,
                    "start_date": "08-06-2026",
                },
            ),
            project_id="123456789",
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 10),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_date, date(2026, 8, 6))

    def test_missing_project_id_is_technical_missing_data(self):
        result = evaluate_kickoff_gap_task(
            (),
            project_id=None,
            closing_date=date(2026, 8, 1),
            today=date(2026, 8, 10),
        )
        self.assertIsNone(result.traffic_light)
        self.assertIn("projektid", result.notes[0])

    def test_project_id_is_read_from_deal(self):
        selection = select_relevant_sales_projects(
            (
                {
                    "id": "deal-1",
                    "Deal_Name": "DS Untermerzbach",
                    "Produkt": "DSB",
                    "Stage": "gewonnen",
                    "Closing_Date": "2026-08-01",
                    "projektid": "987654321",
                },
            ),
            today=date(2026, 8, 4),
        )
        self.assertEqual(selection.projects[0].projects_project_id, "987654321")


if __name__ == "__main__":
    unittest.main()
