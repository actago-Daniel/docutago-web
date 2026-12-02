from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from core.qm.criteria import ContactCheckResult, RelevantSalesProject, TrafficLight
from core.qm.daily_snapshot_service import DataMode, DailySnapshotService
from core.qm.fixture_reader import FixturePortfolioReader
from core.qm.snapshot_repository import SnapshotRepository, snapshot_to_dict
from core.qm.zoho_reader import (
    ActivePortfolioProject,
    ActivePortfolioSnapshot,
    ProjectContactEvaluation,
)


def build_snapshot() -> ActivePortfolioSnapshot:
    project = RelevantSalesProject(
        id="deal-1",
        name="DS | Test",
        product="DSB",
        stage="gewonnen",
        closing_date=date(2026, 1, 1),
        notes=(),
    )
    check = ContactCheckResult(
        last_meeting_date=date(2026, 7, 1),
        reference_date=date(2026, 7, 1),
        reference_source="Meeting",
        workdays_since_contact=10,
        traffic_light=TrafficLight.GREEN,
        notes=(),
    )
    evaluation = ProjectContactEvaluation(
        account_id="account-1",
        account_name="Testkunde",
        advisor_name="Fischer",
        project=project,
        check=check,
        notes=(),
        criterion_id="13",
        criterion_name="Regelmäßiger Kundenkontakt",
    )
    return ActivePortfolioSnapshot(
        projects=(
            ActivePortfolioProject(
                account_id="account-1",
                account_name="Testkunde",
                advisor_name="Fischer",
                project=project,
                evaluations=(evaluation,),
                overall_traffic_light=TrafficLight.GREEN,
            ),
        ),
        results=(evaluation,),
        source_deal_count=1,
        loaded_account_count=1,
        skipped_deal_count=0,
        cancelled=False,
        loaded_at=datetime(2026, 8, 4, 8, 0).astimezone(),
    )


class SnapshotRepositoryTests(unittest.TestCase):
    def test_roundtrip_preserves_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SnapshotRepository(Path(directory) / "cache.db")
            original = build_snapshot()
            repository.save_success(date(2026, 8, 4), original)

            record = repository.load_for_date(date(2026, 8, 4))

            self.assertIsNotNone(record)
            self.assertEqual(record.snapshot.projects[0].project.name, "DS | Test")
            self.assertEqual(
                record.snapshot.results[0].check.traffic_light,
                TrafficLight.GREEN,
            )


class DailySnapshotServiceTests(unittest.TestCase):
    def test_live_loader_runs_only_once_per_day(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"QUALITAGO_CACHE_DIR": directory},
        ):
            repository = SnapshotRepository(Path(directory) / "cache.db")
            calls = []

            def live_loader(**kwargs):
                calls.append(kwargs)
                return build_snapshot()

            service = DailySnapshotService(
                repository,
                live_loader,
                mode=DataMode.LIVE,
            )
            first = service.get_daily_portfolio(business_date=date(2026, 8, 4))
            second = service.get_daily_portfolio(business_date=date(2026, 8, 4))

            self.assertEqual(len(calls), 1)
            self.assertEqual(first.source, "LIVE")
            self.assertEqual(second.source, "CACHE")
            self.assertTrue(second.from_cache)

    def test_failed_live_load_uses_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ,
            {"QUALITAGO_CACHE_DIR": directory},
        ):
            repository = SnapshotRepository(Path(directory) / "cache.db")
            repository.save_success(date(2026, 8, 3), build_snapshot())

            def failing_loader(**kwargs):
                raise RuntimeError("CRM nicht erreichbar")

            service = DailySnapshotService(
                repository,
                failing_loader,
                mode=DataMode.LIVE,
            )
            result = service.get_daily_portfolio(business_date=date(2026, 8, 4))

            self.assertEqual(result.source, "STALE_CACHE")
            self.assertTrue(result.stale)
            self.assertEqual(result.business_date, date(2026, 8, 3))

    def test_fixture_mode_never_calls_live_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fixture.json"
            fixture.write_text(
                json.dumps(snapshot_to_dict(build_snapshot()), ensure_ascii=False),
                encoding="utf-8",
            )
            calls = []

            def live_loader(**kwargs):
                calls.append(kwargs)
                return build_snapshot()

            service = DailySnapshotService(
                SnapshotRepository(Path(directory) / "cache.db"),
                live_loader,
                fixture_reader=FixturePortfolioReader(fixture),
                mode=DataMode.FIXTURE,
            )
            result = service.get_daily_portfolio(business_date=date(2026, 8, 4))

            self.assertEqual(calls, [])
            self.assertEqual(result.source, "FIXTURE")
            self.assertEqual(len(result.snapshot.projects), 1)

    def test_empty_live_snapshot_is_not_cached(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SnapshotRepository(Path(directory) / "cache.db")
            empty_snapshot = ActivePortfolioSnapshot(
                projects=(), results=(), source_deal_count=0,
                loaded_account_count=0, skipped_deal_count=0, cancelled=False,
                loaded_at=datetime(2026, 8, 4, 8, 0).astimezone(),
            )
            service = DailySnapshotService(
                repository,
                lambda **_kwargs: empty_snapshot,
                mode=DataMode.LIVE,
            )

            with self.assertRaisesRegex(RuntimeError, "Keine DSB-/ISB-Verkaufsprojekte"):
                service.get_daily_portfolio(business_date=date(2026, 8, 4))

            self.assertIsNone(repository.load_for_date(date(2026, 8, 4)))

    def test_read_only_repository_loads_existing_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "cache.db"
            SnapshotRepository(database_path).save_success(date(2026, 8, 4), build_snapshot())

            repository = SnapshotRepository(database_path, read_only=True)
            service = DailySnapshotService(
                repository,
                lambda **_kwargs: self.fail("Ein Lese-Client darf nicht aktualisieren"),
                mode=DataMode.LIVE,
            )
            result = service.get_daily_portfolio(business_date=date(2026, 8, 4))

            self.assertEqual(result.source, "CACHE")
            self.assertEqual(len(result.snapshot.projects), 1)


if __name__ == "__main__":
    unittest.main()
