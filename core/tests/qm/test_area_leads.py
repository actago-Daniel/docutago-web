"""Bereichsleitung im Beratervergleich (Account-Feld "Bereichsleiter")."""

from __future__ import annotations

import unittest
from dataclasses import replace
from types import SimpleNamespace

from core.qm.advisor_dashboard import (
    build_advisor_run_summaries,
    complete_rows_with_advisor_users,
    filter_results_for_advisor,
)
from core.qm.snapshot_repository import decode_snapshot, encode_snapshot
from core.qm.zoho_reader import QualitagoZohoReader
from core.tests.qm.test_daily_snapshot import build_snapshot


def result(advisor, account_id, project_id, status):
    return SimpleNamespace(
        advisor_name=advisor,
        account_id=account_id,
        project=SimpleNamespace(id=project_id, product="DSB", name=project_id),
        check=SimpleNamespace(traffic_light=SimpleNamespace(value=status)),
    )


class AreaLeadAggregationTests(unittest.TestCase):
    RESULTS = (
        result("Fischer", "acc-1", "deal-1", "Grün"),
        result("Fischer", "acc-1", "deal-1", "Rot"),
        result("Sturm", "acc-2", "deal-2", "Orange"),
        result("Sturm", "acc-3", "deal-3", "Grün"),
    )
    AREA_LEADS = {"acc-1": "Wiesmann", "acc-2": "Wiesmann"}

    def test_area_lead_row_collects_results_of_its_accounts(self):
        summaries = build_advisor_run_summaries(
            self.RESULTS,
            (("Fischer", 11, 25), ("Sturm", 18, 8)),
            area_lead_rows=(("Andreas Wiesmann", 30, 12),),
            area_leads_by_account=self.AREA_LEADS,
        )
        names = [summary.advisor_name for summary in summaries]
        self.assertEqual(names, ["Fischer", "Sturm", "Andreas Wiesmann"])
        lead = summaries[-1]
        self.assertTrue(lead.area_lead)
        self.assertEqual((lead.ds_assignments, lead.is_assignments, lead.portfolio_total), (30, 12, 42))
        self.assertEqual(lead.checked_projects, 2)
        self.assertEqual(lead.result_count, 3)
        self.assertEqual((lead.green, lead.orange, lead.red), (1, 1, 1))
        # Beraterzeilen bleiben unveraendert.
        self.assertFalse(summaries[0].area_lead)
        self.assertEqual(summaries[1].result_count, 2)

    def test_area_lead_who_is_also_advisor_gets_separate_row(self):
        summaries = build_advisor_run_summaries(
            self.RESULTS,
            (("Fischer", 11, 25), ("Sturm", 18, 8), ("Wiesmann", 2, 0)),
            area_lead_rows=(("Wiesmann", 30, 12),),
            area_leads_by_account=self.AREA_LEADS,
        )
        names = [summary.advisor_name for summary in summaries]
        self.assertIn("Wiesmann", names)
        self.assertIn("Wiesmann (Bereichsleitung)", names)

    def test_filter_results_for_area_lead(self):
        matches = filter_results_for_advisor(
            self.RESULTS,
            "Andreas Wiesmann",
            (("Fischer", 11, 25), ("Sturm", 18, 8)),
            area_lead=True,
            area_lead_rows=(("Andreas Wiesmann", 30, 12),),
            area_leads_by_account=self.AREA_LEADS,
        )
        self.assertEqual([item.project.id for item in matches], ["deal-1", "deal-1", "deal-2"])
        suffixed = filter_results_for_advisor(
            self.RESULTS,
            "Andreas Wiesmann (Bereichsleitung)",
            (),
            area_lead=True,
            area_lead_rows=(("Andreas Wiesmann", 30, 12),),
            area_leads_by_account=self.AREA_LEADS,
        )
        self.assertEqual(len(suffixed), 3)

    def test_role_completion_skips_area_leads(self):
        rows = complete_rows_with_advisor_users(
            (("Max Fischer", 3, 1),),
            {"fischer": "Max Fischer", "wiesmann": "Andreas Wiesmann"},
            {"fischer": "Beratung", "wiesmann": "Bereichsleitung"},
            exclude_names=["Andreas Wiesmann"],
        )
        self.assertEqual(rows, (("Max Fischer", 3, 1),))


class FakeCrm:
    """Accounts mit Bereichsleiter-Feld, seitenweise gelesen."""

    def __init__(self, with_metadata: bool = True) -> None:
        self.queries: list[str] = []
        self.with_metadata = with_metadata

    def get_fields(self, parent, module):
        if not self.with_metadata:
            raise RuntimeError("NO_PERMISSION")
        return [
            {"api_name": "Account_Name", "field_label": "Firmenname"},
            {"api_name": "Bereichsleiter_DS", "field_label": "Bereichsleiter"},
        ]

    def crm_coql(self, parent, query):
        self.queries.append(query)
        if "Bereichsleiter_DS" in query and "id > '0'" in query:
            return [
                {"id": "1", "Berater_DSB": {"name": "Fischer"}, "Berater_ISB": {"name": "Fischer"},
                 "Bereichsleiter_DS": {"name": "Wiesmann", "id": "9"}},
                {"id": "2", "Berater_DSB": {"name": "Sturm"}, "Berater_ISB": None,
                 "Bereichsleiter_DS": {"name": "Wiesmann", "id": "9"}},
                {"id": "3", "Berater_DSB": None, "Berater_ISB": {"name": "Sturm"},
                 "Bereichsleiter_DS": {"name": "Spinnler", "id": "8"}},
            ]
        if "Bereichsleiter " in query or "Bereichsleiter," in query:
            # Feld "Bereichsleiter" existiert nicht.
            raise RuntimeError("INVALID_QUERY")
        raise AssertionError(query)


class AreaLeadReaderTests(unittest.TestCase):
    def test_reads_field_from_metadata_and_counts_accounts(self):
        crm = FakeCrm()
        reader = QualitagoZohoReader(crm, parent=object())
        field, assignments, by_account = reader._load_area_lead_assignments()
        self.assertEqual(field, "Bereichsleiter_DS")
        self.assertEqual(assignments, (("Spinnler", 0, 1), ("Wiesmann", 2, 1)))
        self.assertEqual(by_account, (("1", "Wiesmann"), ("2", "Wiesmann"), ("3", "Spinnler")))

    def test_without_field_returns_empty(self):
        class NoFieldCrm(FakeCrm):
            def get_fields(self, parent, module):
                return [{"api_name": "Account_Name", "field_label": "Firmenname"}]

            def crm_coql(self, parent, query):
                raise RuntimeError("INVALID_QUERY")

        reader = QualitagoZohoReader(NoFieldCrm(), parent=object())
        self.assertEqual(reader._load_area_lead_assignments(), ("", (), ()))

    def test_snapshot_roundtrip_keeps_area_leads(self):
        original = replace(
            build_snapshot(),
            area_lead_assignments=(("Wiesmann", 2, 1),),
            area_leads_by_account=(("1", "Wiesmann"),),
            area_lead_field="Bereichsleiter",
        )
        restored = decode_snapshot(encode_snapshot(original))
        self.assertEqual(restored.area_lead_assignments, (("Wiesmann", 2, 1),))
        self.assertEqual(restored.area_leads_by_account, (("1", "Wiesmann"),))
        self.assertEqual(restored.area_lead_field, "Bereichsleiter")
        old = decode_snapshot(encode_snapshot(build_snapshot()))
        self.assertEqual(old.area_lead_assignments, ())
        self.assertEqual(old.area_lead_field, "")


if __name__ == "__main__":
    unittest.main()


class TotalRowTests(unittest.TestCase):
    def test_total_sums_advisor_rows_but_not_area_leads(self):
        from core.qm.advisor_dashboard import TOTAL_NAME, filter_summaries_by_role, total_summary

        summaries = build_advisor_run_summaries(
            AreaLeadAggregationTests.RESULTS,
            (("Fischer", 11, 25), ("Sturm", 18, 8)),
            area_lead_rows=(("Andreas Wiesmann", 30, 12),),
            area_leads_by_account=AreaLeadAggregationTests.AREA_LEADS,
        )
        total = total_summary(summaries)
        self.assertTrue(total.is_total)
        self.assertEqual(total.advisor_name, TOTAL_NAME)
        self.assertEqual((total.ds_assignments, total.is_assignments, total.portfolio_total), (29, 33, 62))
        self.assertEqual(total.checked_projects, 3)
        self.assertEqual(total.result_count, 4)
        self.assertEqual((total.green, total.orange, total.red, total.escalation), (2, 1, 1, 0))
        # Gesamtzeile bleibt beim Rollenfilter sichtbar.
        visible, hidden = filter_summaries_by_role(
            (*summaries, total), {"fischer": "Beratung", "sturm": "Beratung", "wiesmann": "IT"}, ("Beratung",)
        )
        self.assertIn(TOTAL_NAME, [item.advisor_name for item in visible])
        self.assertEqual([item.advisor_name for item in hidden], ["Andreas Wiesmann"])
