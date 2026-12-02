"""Tests zu #36346: Projects-Aufgaben nur für ausgewertete Projekte laden.

Aufruf aus dem Projektordner:
    python -m unittest core.tests.qm.test_projects_relevant_only -v
"""

from __future__ import annotations

import unittest

from core.qm.zoho_reader import QualitagoZohoReader


class FakeProjectsReader:
    def __init__(self) -> None:
        self.loaded: list[str] = []

    def load_project_tasks(self, project_id, *, cancel_flag=None):
        self.loaded.append(project_id)
        return ({"name": f"Aufgabe {project_id}"},)


DEALS = (
    {"id": "d1", "projektid": "111"},
    {"id": "d2", "projektid": "222"},
    {"id": "d3", "projektid": "333"},
    {"id": "d4", "projektid": ""},
)


class RelevantProjectsTests(unittest.TestCase):
    def _reader(self) -> tuple[QualitagoZohoReader, FakeProjectsReader]:
        projects = FakeProjectsReader()
        reader = QualitagoZohoReader(crm=None, parent=object(), projects_reader=projects)
        return reader, projects

    def test_without_filter_all_projects_are_loaded(self):
        reader, projects = self._reader()
        tasks, errors = reader._load_tasks_for_deals(DEALS)
        self.assertEqual(projects.loaded, ["111", "222", "333"])
        self.assertEqual(errors, {})

    def test_only_relevant_projects_are_loaded(self):
        reader, projects = self._reader()
        with self.assertLogs("core.qm.zoho_reader", level="INFO") as logs:
            tasks, _ = reader._load_tasks_for_deals(DEALS, only_project_ids=("333", "111", "111"))

        self.assertEqual(projects.loaded, ["333", "111"])
        self.assertEqual(set(tasks), {"111", "333"})
        self.assertIn("Projects: 2 von 3 Projekten werden geladen", "\n".join(logs.output))

    def test_empty_filter_loads_nothing(self):
        reader, projects = self._reader()
        reader._load_tasks_for_deals(DEALS, only_project_ids=())
        self.assertEqual(projects.loaded, [])


if __name__ == "__main__":
    unittest.main()
