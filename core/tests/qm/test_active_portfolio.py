from __future__ import annotations

import unittest
from datetime import date, datetime, timezone

from core.qm.criteria import TrafficLight, select_relevant_sales_projects
from core.qm.zoho_reader import (
    AccountContactSnapshot,
    QualitagoZohoReader,
    evaluate_account_contact_snapshot,
)


class ContractSelectionTests(unittest.TestCase):
    def test_cancelled_contract_is_not_active_on_end_date(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "DS Test",
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": "2026-08-04",
                "Vertragsende": "2026-12-31",
            },),
            today=date(2026, 8, 4),
        )
        self.assertFalse(selection.eligible)

    def test_cancelled_at_has_priority_over_contract_end(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "IS Test",
                "Produkt": "ISB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": "2026-08-03",
                "Vertragsende": "2026-12-31",
            },),
            today=date(2026, 8, 4),
        )
        self.assertFalse(selection.eligible)

    def test_unreadable_cancelled_at_falls_back_to_contract_end(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "DS Wackersberg",
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": "Jahresende",
                "Vertragsende": "2026-12-31",
            },),
            today=date(2026, 9, 24),
        )
        self.assertTrue(selection.eligible)
        project = selection.projects[0]
        self.assertIsNone(project.warning_status)
        self.assertEqual(project.effective_end_date, date(2026, 12, 31))
        self.assertTrue(any("Vertragsende" in note for note in project.notes))

    def test_unreadable_cancelled_at_without_contract_end_keeps_warning(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "DS Ohne Vertragsende",
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": "Jahresende",
                "Vertragsende": None,
            },),
            today=date(2026, 9, 24),
        )
        self.assertTrue(selection.eligible)
        self.assertEqual(
            selection.projects[0].warning_status, "Gekündigt-zum-Datum ungültig"
        )

    def test_german_date_format_is_accepted(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "DS Deutsch",
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": "31.12.2026",
                "Vertragsende": None,
            },),
            today=date(2026, 9, 24),
        )
        self.assertTrue(selection.eligible)
        project = selection.projects[0]
        self.assertIsNone(project.warning_status)
        self.assertEqual(project.cancelled_at, date(2026, 12, 31))

    def test_crm_product_names_are_mapped_to_dsb_and_isb(self):
        selection = select_relevant_sales_projects(
            (
                {"id": "1", "Deal_Name": "DS | A", "Produkt": "Datenschutz", "Stage": "Gewonnen"},
                {"id": "2", "Deal_Name": "IS | A", "Produkt": "Informationssicherheit", "Stage": "gewonnen"},
                {"id": "3", "Deal_Name": "LSI | A", "Produkt": "LSI-Siegel", "Stage": "gewonnen"},
                {"id": "4", "Deal_Name": "DMS | A", "Produkt": "DMS (otris privacy)", "Stage": "gewonnen"},
            ),
            today=date(2026, 10, 7),
        )
        self.assertEqual(selection.products, ("DSB", "ISB"))
        self.assertEqual([project.product for project in selection.projects], ["DSB", "ISB"])

    def test_missing_end_dates_remain_visible_with_warning(self):
        selection = select_relevant_sales_projects(
            ({
                "id": "1",
                "Deal_Name": "DS Ohne Ende",
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "gek_ndigt_zum": None,
                "Vertragsende": None,
            },),
            today=date(2026, 8, 4),
        )
        self.assertTrue(selection.eligible)
        self.assertEqual(selection.projects[0].warning_status, "Vertragsende fehlt")


class FakeCrm:
    def __init__(self):
        self.queries = []

    def crm_coql(self, parent, query):
        self.queries.append(query)
        if "FROM Deals" in query:
            if "id >" in query:
                return []
            if "LIMIT 0," not in query:
                return []
            return [{
                "id": "9001",
                "Deal_Name": "DS Musterstadt",
                "Account_Name": {"id": "1001", "name": "Musterstadt"},
                "Account_Name.Account_Name": "Musterstadt",
                "Account_Name.Berater_DSB": {"name": "Fischer", "id": "77"},
                "Account_Name.Berater_ISB": None,
                "Produkt": "DSB",
                "Stage": "Vertrag gekündigt",
                "Closing_Date": "2026-01-01",
                "gek_ndigt_zum": None,
                "Vertragsende": None,
            }]
        if "FROM Events" in query or "FROM Calls" in query:
            return []
        if "FROM Accounts" in query:
            if "Account_Name, Berater_DSB" in query:
                return [{
                    "id": "1001",
                    "Account_Name": "Musterstadt",
                    "Berater_DSB": {"name": "Fischer", "id": "77"},
                    "Berater_ISB": None,
                }]
            return [{"id": "1001"}]
        raise AssertionError(query)


class PortfolioReaderTests(unittest.TestCase):
    def test_reader_builds_project_with_warning_and_criteria(self):
        crm = FakeCrm()
        reader = QualitagoZohoReader(crm, parent=object())
        snapshot = reader.load_active_contract_portfolio(
            today=date(2026, 8, 4),
            as_of=datetime(2026, 8, 4, 10, 0, tzinfo=timezone.utc),
        )

        self.assertFalse(snapshot.cancelled)
        self.assertEqual(snapshot.loaded_account_count, 1)
        self.assertEqual(len(snapshot.projects), 1)
        project = snapshot.projects[0]
        self.assertEqual(project.account_name, "Musterstadt")
        self.assertEqual(project.advisor_name, "Fischer")
        self.assertEqual(project.warning_status, "Vertragsende fehlt")
        self.assertEqual(len(project.evaluations), 23)
        self.assertEqual(project.overall_traffic_light, TrafficLight.ESCALATION)
        self.assertTrue(any("What_Id in ('1001')" in query for query in crm.queries))

    def test_webcheck_is_evaluated_for_dsb_but_not_isb(self):
        snapshot = AccountContactSnapshot(
            account_id="1001",
            account_name="Musterstadt",
            advisor_dsb="Fischer",
            advisor_isb="Müller",
            meetings=(),
            project_tasks=(),
            project_task_errors=(),
            deals=(
                {
                    "id": "dsb-1", "Deal_Name": "DSB", "Produkt": "DSB",
                    "Stage": "gewonnen", "Closing_Date": "2026-08-01",
                },
                {
                    "id": "isb-1", "Deal_Name": "ISB", "Produkt": "ISB",
                    "Stage": "gewonnen", "Closing_Date": "2026-08-01",
                },
            ),
        )

        results = evaluate_account_contact_snapshot(snapshot, today=date(2026, 8, 4))
        for criterion_id in ("4", "5"):
            projects = {
                result.project.product
                for result in results
                if result.criterion_id == criterion_id
            }
            self.assertEqual(projects, {"DSB"})
        initial_effort_projects = {
            result.project.product for result in results if result.criterion_id == "7"
        }
        self.assertEqual(initial_effort_projects, {"DSB", "ISB"})
        result_presentation_projects = {
            result.project.product for result in results if result.criterion_id == "6"
        }
        self.assertEqual(result_presentation_projects, {"DSB", "ISB"})
        review_projects = {
            result.project.product for result in results if result.criterion_id == "19"
        }
        self.assertEqual(review_projects, {"DSB", "ISB"})
        review_names = {
            result.project.product: result.criterion_name
            for result in results
            if result.criterion_id == "19"
        }
        self.assertEqual(review_names, {
            "DSB": "Review DSMS-Dokumente (bei Bedarf Aufgaben erstellen)",
            "ISB": "Review ISEC-Dokumente (bei Bedarf Aufgaben erstellen)",
        })
        webcheck_review_projects = {
            result.project.product for result in results if result.criterion_id == "20"
        }
        self.assertEqual(webcheck_review_projects, {"DSB"})
        inquiry_projects = {
            result.project.product for result in results if result.criterion_id == "21"
        }
        self.assertEqual(inquiry_projects, {"DSB", "ISB"})
        follow_up_projects = {
            result.project.product for result in results if result.criterion_id == "22"
        }
        self.assertEqual(follow_up_projects, {"DSB", "ISB"})
        advisor_change_projects = {
            result.project.product for result in results if result.criterion_id == "24"
        }
        self.assertEqual(advisor_change_projects, {"DSB", "ISB"})
        offboarding_projects = {
            result.project.product for result in results if result.criterion_id == "25"
        }
        self.assertEqual(offboarding_projects, {"DSB", "ISB"})
        lsi_seal_projects = {
            result.project.product for result in results if result.criterion_id == "28"
        }
        self.assertEqual(lsi_seal_projects, {"DSB", "ISB"})


if __name__ == "__main__":
    unittest.main()
