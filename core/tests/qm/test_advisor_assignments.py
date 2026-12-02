from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from core.qm.snapshot_repository import (
    SnapshotRepository,
    decode_snapshot,
    encode_snapshot,
)
from core.qm.zoho_reader import (
    QualitagoZohoReader,
    advisor_assignments_from_projects,
)
from core.tests.qm.test_daily_snapshot import build_snapshot


class GroupedCrm:
    """COQL mit GROUP BY wird unterstützt."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    def crm_coql(self, parent, query):
        self.queries.append(query)
        if "GROUP BY Berater_DSB" in query:
            return [
                {"Berater_DSB": {"name": "Fischer", "id": "1"}, "COUNT(id)": 11},
                {"Berater_DSB": {"name": "Funer", "id": "2"}, "COUNT(id)": "29"},
            ]
        if "GROUP BY Berater_ISB" in query:
            return [
                {"Berater_ISB": {"name": "Fischer", "id": "1"}, "count(id)": 25},
                {"Berater_ISB": {"name": "Limbrunner", "id": "3"}, "count(id)": 52},
            ]
        raise AssertionError(query)


class PagedCrm:
    """GROUP BY schlägt fehl, Accounts werden seitenweise gelesen."""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.rows = [
            {"id": "1", "Berater_DSB": {"name": "Fischer"}, "Berater_ISB": {"name": "Fischer"}},
            {"id": "2", "Berater_DSB": {"name": "Fischer"}, "Berater_ISB": None},
            {"id": "3", "Berater_DSB": None, "Berater_ISB": {"name": "Limbrunner"}},
        ]

    def crm_coql(self, parent, query):
        self.queries.append(query)
        if "GROUP BY" in query:
            raise RuntimeError("INVALID_QUERY")
        if "id > '0'" in query:
            return list(self.rows)
        raise AssertionError(query)


class AdvisorAssignmentTests(unittest.TestCase):
    def test_grouped_query_counts_per_advisor(self):
        reader = QualitagoZohoReader(GroupedCrm(), parent=object())
        assignments = reader._load_advisor_assignment_counts()
        self.assertEqual(assignments, (
            ("Fischer", 11, 25),
            ("Funer", 29, 0),
            ("Limbrunner", 0, 52),
        ))

    def test_paged_fallback_when_group_by_is_unsupported(self):
        crm = PagedCrm()
        reader = QualitagoZohoReader(crm, parent=object())
        assignments = reader._load_advisor_assignment_counts()
        self.assertEqual(assignments, (
            ("Fischer", 2, 1),
            ("Limbrunner", 0, 1),
        ))
        self.assertTrue(any("ORDER BY id ASC" in query for query in crm.queries))

    def test_assignments_derived_from_projects(self):
        snapshot = build_snapshot()
        self.assertEqual(
            advisor_assignments_from_projects(snapshot.projects),
            (("Fischer", 1, 0),),
        )

    def test_snapshot_roundtrip_keeps_assignments(self):
        original = replace(
            build_snapshot(),
            advisor_assignments=(("Fischer", 11, 25),),
            advisor_assignments_source="CRM-Accounts vom 24.09.2026",
        )
        restored = decode_snapshot(encode_snapshot(original))
        self.assertEqual(restored.advisor_assignments, (("Fischer", 11, 25),))
        self.assertEqual(restored.advisor_assignments_source, "CRM-Accounts vom 24.09.2026")

        with tempfile.TemporaryDirectory() as directory:
            repository = SnapshotRepository(Path(directory) / "cache.db")
            repository.save_success(date(2026, 9, 24), original)
            record = repository.load_for_date(date(2026, 9, 24))
            self.assertEqual(record.snapshot.advisor_assignments, (("Fischer", 11, 25),))

    def test_old_snapshot_without_assignments_still_decodes(self):
        restored = decode_snapshot(encode_snapshot(build_snapshot()))
        self.assertEqual(restored.advisor_assignments, ())
        self.assertEqual(restored.advisor_assignments_source, "")


if __name__ == "__main__":
    unittest.main()
