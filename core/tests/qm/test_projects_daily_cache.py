from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace

from core.qm.projects_reader import ZohoProjectsReader


class InMemoryTaskCache:
    """Small cache double; keeps reader tests independent of SQLite permissions."""

    def __init__(self):
        self.records = {}

    def load(self, business_date, project_id, *, include_subtasks):
        return self.records.get((business_date, project_id, include_subtasks))

    def save(self, business_date, project_id, tasks, *, include_subtasks):
        record = SimpleNamespace(tasks=tuple(dict(task) for task in tasks))
        self.records[(business_date, project_id, include_subtasks)] = record
        return record


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self.text = ""

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, *, params, headers, timeout):
        self.calls.append((url, params, headers, timeout))
        return FakeResponse(
            {
                "tasks": [
                    {
                        "id": "task-1",
                        "name": "Kick-Off durchfuehren",
                        "completed": True,
                    },
                    {
                        "id": "task-2",
                        "name": "GAP-Analyse durchfuehren",
                        "completed": True,
                    },
                ]
            }
        )


class ProjectsDailyCacheTests(unittest.TestCase):
    def test_same_project_is_read_from_api_only_once_per_day(self):
        cache = InMemoryTaskCache()
        session = FakeSession()
        token_calls = []

        def token_getter():
            token_calls.append(True)
            return "token"

        first_reader = ZohoProjectsReader(
            token_getter,
            portal_id="portal-1",
            session=session,
            request_interval_seconds=0,
            task_cache=cache,
            business_date_getter=lambda: date(2026, 8, 4),
        )
        second_reader = ZohoProjectsReader(
            token_getter,
            portal_id="portal-1",
            session=session,
            request_interval_seconds=0,
            task_cache=cache,
            business_date_getter=lambda: date(2026, 8, 4),
        )

        first = first_reader.load_project_tasks("123456789")
        second = second_reader.load_project_tasks("123456789")

        self.assertEqual(first, second)
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(len(token_calls), 1)

    def test_next_day_reads_api_again(self):
        cache = InMemoryTaskCache()
        session = FakeSession()

        first_reader = ZohoProjectsReader(
                lambda: "token",
                portal_id="portal-1",
                session=session,
                request_interval_seconds=0,
                task_cache=cache,
                business_date_getter=lambda: date(2026, 8, 4),
        )
        next_day_reader = ZohoProjectsReader(
                lambda: "token",
                portal_id="portal-1",
                session=session,
                request_interval_seconds=0,
                task_cache=cache,
                business_date_getter=lambda: date(2026, 8, 5),
        )

        first_reader.load_project_tasks("123456789")
        next_day_reader.load_project_tasks("123456789")

        self.assertEqual(len(session.calls), 2)

    def test_cancelled_partial_load_is_not_cached(self):
        cache = InMemoryTaskCache()
        session = FakeSession()
        cancelled = [False]

        reader = ZohoProjectsReader(
                lambda: "token",
                portal_id="portal-1",
                session=session,
                request_interval_seconds=0,
                task_cache=cache,
                business_date_getter=lambda: date(2026, 8, 4),
        )

        def cancel_flag():
            value = cancelled[0]
            cancelled[0] = True
            return value

        reader.load_project_tasks("123456789", cancel_flag=cancel_flag)
        cached = cache.load(
            date(2026, 8, 4),
            "123456789",
            include_subtasks=True,
        )
        self.assertIsNone(cached)


if __name__ == "__main__":
    unittest.main()
