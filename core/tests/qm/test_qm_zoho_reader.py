from __future__ import annotations

import unittest
from datetime import date, datetime, timezone

from core.qm.criteria import TrafficLight
from core.qm.calls_cache import MemoryCallsCache
from core.qm.zoho_reader import (
    QualitagoZohoReader,
    evaluate_account_contact_snapshot,
)


class FakeZohoCRM:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def crm_coql(self, parent, query: str):
        self.queries.append(query)
        if "FROM Accounts" in query:
            return [{"id": "123", "Account_Name": "Testmandant"}]
        if "FROM Deals" in query:
            return [
                {
                    "id": "deal-dsb",
                    "Deal_Name": "DS-Testprojekt",
                    "Produkt": "DSB",
                    "Stage": "gewonnen",
                    "Closing_Date": "2026-01-01",
                    "gek_ndigt_zum": None,
                    "Vertragsende": None,
                },
                {
                    "id": "deal-isb",
                    "Deal_Name": "IS-Testprojekt",
                    "Produkt": "ISB",
                    "Stage": "gewonnen",
                    "Closing_Date": "2026-02-01",
                    "gek_ndigt_zum": None,
                    "Vertragsende": None,
                },
                {
                    "id": "deal-lsi",
                    "Produkt": "LSI",
                    "Stage": "gewonnen",
                    "Closing_Date": "2026-03-01",
                },
            ]
        if "FROM Events" in query:
            return [{
                "id": "meeting-1",
                "Event_Title": "Kick-Off + GAP-Analyse",
                "Start_DateTime": "2026-07-31T10:00:00+02:00",
            }]
        if "FROM Calls" in query:
            return []
        if "FROM CustomModule9" in query:
            return [{"id": "facility-1", "Account": {"id": "123"}}]
        raise AssertionError(f"Unerwartete Abfrage: {query}")

    def get_fields(self, parent, module: str):
        if module != "CustomModule9":
            raise AssertionError(module)
        return [{
            "api_name": "Account",
            "data_type": "lookup",
            "lookup": {"module": {"api_name": "Accounts"}},
        }]


class QualitagoZohoReaderTests(unittest.TestCase):
    def setUp(self):
        self.crm = FakeZohoCRM()
        self.reader = QualitagoZohoReader(
            self.crm,
            parent=object(),
            calls_cache=MemoryCallsCache(),
        )

    def test_reader_loads_only_required_account_deal_and_meeting_fields(self):
        snapshot = self.reader.load_account_contact_snapshot(
            "123",
            as_of=datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(snapshot.account_name, "Testmandant")
        self.assertEqual(len(snapshot.deals), 3)
        self.assertEqual(len(snapshot.meetings), 1)
        self.assertEqual(len(self.crm.queries), 9)
        self.assertTrue(all(query.lstrip().upper().startswith("SELECT ") for query in self.crm.queries))
        self.assertIn("ORDER BY Start_DateTime DESC LIMIT 200", self.crm.queries[2])
        self.assertIn("Event_Title", self.crm.queries[2])
        self.assertNotIn("Subject", self.crm.queries[2])
        self.assertIn("Call_Start_Time", self.crm.queries[3])
        self.assertIn("DS_Beraterwechsel_zum", self.crm.queries[4])
        self.assertIn("ISEC_Beraterwechsel_zum", self.crm.queries[5])
        self.assertIn("LSI_Siegel_erteilt_am", self.crm.queries[6])
        self.assertIn("Typ FROM Accounts", self.crm.queries[7])
        self.assertIn("FROM CustomModule9", self.crm.queries[8])

    def test_portfolio_deal_query_is_limited_to_relevant_products(self):
        self.reader._load_portfolio_deals(lambda: False, lambda _text: None)
        # Erst werden die im CRM vorhandenen Phasen gelesen, dann je relevanter
        # Phase die Projekte; der Fake kennt nur die Phase "gewonnen".
        self.assertEqual(len(self.crm.queries), 2)
        self.assertIn("SELECT Stage FROM Deals", self.crm.queries[0])
        self.assertTrue(all(
            "Produkt in ('DSB','ISB','Datenschutz','Informationssicherheit')" in query
            for query in self.crm.queries
        ))
        self.assertTrue(any("Stage = 'gewonnen'" in query for query in self.crm.queries))
        self.assertFalse(any("Stage = 'Vertrag gekündigt'" in query for query in self.crm.queries))

    def test_portfolio_deal_query_uses_crm_spelling_of_stages(self):
        class StageCrm:
            def __init__(self):
                self.queries = []

            def crm_coql(self, parent, query):
                self.queries.append(query)
                if query.startswith("SELECT Stage FROM Deals"):
                    return [{"Stage": "Gewonnen"}, {"Stage": "Angebot"}, {"Stage": "Vertrag gekündigt"}]
                return []

        crm = StageCrm()
        QualitagoZohoReader(crm, parent=object())._load_portfolio_deals(
            lambda: False, lambda _text: None
        )
        self.assertTrue(any("Stage = 'Gewonnen'" in query for query in crm.queries))
        self.assertTrue(any("Stage = 'Vertrag gekündigt'" in query for query in crm.queries))
        self.assertFalse(any("Stage = 'Angebot'" in query for query in crm.queries))

    def test_account_search_uses_partial_name_and_is_limited(self):
        results = self.reader.search_accounts("Gilching")

        self.assertEqual(results[0].account_id, "123")
        self.assertEqual(results[0].account_name, "Testmandant")
        self.assertIn("Account_Name like '%Gilching%'", self.crm.queries[0])
        self.assertIn("ORDER BY Account_Name ASC LIMIT 25", self.crm.queries[0])

    def test_account_search_uses_exact_numeric_id(self):
        self.reader.search_accounts("245975000000308915")

        self.assertIn("WHERE id = '245975000000308915'", self.crm.queries[0])

    def test_account_search_validates_term_before_query(self):
        for invalid_term in ("", " ", "G"):
            with self.subTest(invalid_term=invalid_term):
                with self.assertRaises(ValueError):
                    self.reader.search_accounts(invalid_term)

        self.assertEqual(self.crm.queries, [])

    def test_account_search_escapes_coql_string_literal(self):
        self.reader.search_accounts("O'Reilly\\Süd")

        self.assertIn("O\\'Reilly\\\\Süd", self.crm.queries[0])

    def test_reader_rejects_non_numeric_account_id_before_query(self):
        with self.assertRaises(ValueError):
            self.reader.load_account_contact_snapshot("123 OR 1=1")

        self.assertEqual(self.crm.queries, [])

    def test_evaluation_returns_one_result_per_relevant_project(self):
        snapshot = self.reader.load_account_contact_snapshot(
            "123",
            as_of=datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc),
        )
        results = evaluate_account_contact_snapshot(snapshot, today=date(2026, 8, 3))

        criteria_by_product = {
            product: {
                result.criterion_id
                for result in results
                if result.project.product == product
            }
            for product in ("DSB", "ISB")
        }
        self.assertEqual(
            criteria_by_product["DSB"],
            {"1", "2", "3", "4", "5", "6", "7", "8", "9", "12", "13", "16", "17", "18", "19", "20", "21", "22", "24", "25", "27", "28", "29"},
        )
        self.assertEqual(
            criteria_by_product["ISB"],
            {"1", "2", "3", "6", "7", "8", "9", "12", "13", "16", "17", "18", "19", "21", "22", "24", "25", "27", "28", "29"},
        )
        regular_contact_results = [
            result for result in results if result.criterion_id == "13"
        ]
        self.assertTrue(
            all(result.check.traffic_light == TrafficLight.GREEN for result in regular_contact_results)
        )
        self.assertTrue(
            all(result.check.reference_source == "Meeting" for result in regular_contact_results)
        )


if __name__ == "__main__":
    unittest.main()
