from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_gap_analysis_documents


class GapAnalysisDocumentsRuleTests(unittest.TestCase):
    def test_all_three_folders_with_files_are_green(self):
        result = evaluate_gap_analysis_documents(
            (), file_counts={
                "Compliance Tool": 1,
                "Begehungsprotokolle": 2,
                "Mitschriften": 1,
            },
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_missing_document_after_six_workdays_is_orange(self):
        result = evaluate_gap_analysis_documents(
            ({"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2026-07-28"},),
            file_counts={
                "Compliance Tool": 1,
                "Begehungsprotokolle": 0,
                "Mitschriften": 1,
            },
            today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)
        self.assertIn("Begehungsprotokolle", result.notes[0])

    def test_unreadable_folder_is_not_evaluated(self):
        result = evaluate_gap_analysis_documents(
            (), file_counts={
                "Compliance Tool": None,
                "Begehungsprotokolle": 1,
                "Mitschriften": 1,
            },
        )
        self.assertIsNone(result.traffic_light)


if __name__ == "__main__":
    unittest.main()
