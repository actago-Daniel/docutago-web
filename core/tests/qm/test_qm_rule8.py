from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_measure_plan_file


class MeasurePlanRuleTests(unittest.TestCase):
    def test_excel_file_is_green(self):
        result = evaluate_measure_plan_file((), file_count=1, today=date(2026, 8, 5))
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_dsb_result_names_the_dsb_folder(self):
        result = evaluate_measure_plan_file((), file_count=1, product="DSB")
        self.assertIn("Datenschutz/04. TOM/4.1 Maßnahmenpläne", result.notes[0])

    def test_missing_file_after_six_workdays_is_orange(self):
        result = evaluate_measure_plan_file(
            ({"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2026-07-28"},),
            file_count=0,
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_missing_file_without_presentation_is_not_evaluated(self):
        result = evaluate_measure_plan_file((), file_count=0, today=date(2026, 8, 5))
        self.assertIsNone(result.traffic_light)


if __name__ == "__main__":
    unittest.main()
