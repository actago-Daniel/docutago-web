"""Tests zu #36346 Punkt 5: Termine nach Produkt trennen.

Ein Termin des DSB zählt nicht für ISEC und umgekehrt (Beispiel Gemeinde Polling:
Jahresgespräch des DSB machte das ISEC-Jahresgespräch grün).

Aufruf aus dem Projektordner:
    python -m unittest core.tests.qm.test_product_meetings -v
"""

from __future__ import annotations

import unittest
from datetime import date

from core.qm.zoho_reader import (
    AccountContactSnapshot,
    _meeting_products,
    _meetings_for_product,
    evaluate_account_contact_snapshot,
)

TODAY = date(2026, 10, 22)

DEALS = (
    {
        "id": "dsb-1", "Produkt": "DSB", "Stage": "gewonnen", "Closing_Date": "2024-01-15",
        "Account_Name.Berater_DSB": {"id": "u-dsb", "name": "Anna Datenschutz"},
        "Account_Name.Berater_ISB": {"id": "u-isb", "name": "Ben Sicherheit"},
    },
    {
        "id": "isb-1", "Produkt": "ISB", "Stage": "gewonnen", "Closing_Date": "2024-01-15",
        "Account_Name.Berater_DSB": {"id": "u-dsb", "name": "Anna Datenschutz"},
        "Account_Name.Berater_ISB": {"id": "u-isb", "name": "Ben Sicherheit"},
    },
)


def _meeting(owner, title="Jahresgespräch", start="2026-10-01T09:00:00+02:00", end="2026-10-01T12:00:00+02:00",
             produkt=None):
    meeting = {"id": title + str(owner), "Event_Title": title, "Start_DateTime": start,
               "End_DateTime": end, "Owner": owner}
    if produkt is not None:
        meeting["Produkt"] = produkt
    return meeting


def _snapshot(meetings, advisor_dsb="Anna Datenschutz", advisor_isb="Ben Sicherheit", deals=DEALS):
    return AccountContactSnapshot(
        account_id="1", account_name="Gemeinde Polling",
        advisor_dsb=advisor_dsb, advisor_isb=advisor_isb,
        deals=deals, meetings=tuple(meetings),
    )


class MeetingsForProductTests(unittest.TestCase):
    def test_meeting_of_dsb_advisor_does_not_count_for_isb(self):
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz", "id": "u-dsb"})])
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 0)

    def test_meeting_of_isb_advisor_does_not_count_for_dsb(self):
        snapshot = _snapshot([_meeting({"name": "Ben Sicherheit"})])
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 0)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_owner_with_id_only_is_recognised(self):
        snapshot = _snapshot([_meeting({"id": "u-dsb"})])
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 0)

    def test_meeting_of_third_person_counts_for_both(self):
        # z. B. früherer Berater, Bereichsleitung oder Backoffice
        snapshot = _snapshot([_meeting({"name": "Carla Vorgängerin"})])
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_same_advisor_for_both_products_counts_for_both(self):
        deals = tuple(
            dict(deal, **{"Account_Name.Berater_ISB": {"id": "u-dsb", "name": "Anna Datenschutz"}})
            for deal in DEALS
        )
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"})],
                             advisor_isb="Anna Datenschutz", deals=deals)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_without_dsb_advisor_nothing_is_filtered_for_isb(self):
        deals = tuple({k: v for k, v in deal.items() if k != "Account_Name.Berater_DSB"} for deal in DEALS)
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"})], advisor_dsb=None, deals=deals)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_dsb_meeting_does_not_count_for_isb_even_without_isb_advisor(self):
        deals = tuple({k: v for k, v in deal.items() if k != "Account_Name.Berater_ISB"} for deal in DEALS)
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"})], advisor_isb=None, deals=deals)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 0)
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)


class JointMeetingTests(unittest.TestCase):
    """Rückmeldung Tatjana 28.10.2026: gemeinsame Termine zählen für beide Produkte.

    Erkennbar am Feld „Produkt“ des Meetings (im CRM z. B. „Informationssicherheit,
    Datenschutz“ bei „ISEC+DS Sensibilisierung“). Teilnehmer werden im CRM nicht
    gepflegt (Stichprobe 28.10.: 0 von 40 Meetings mit anderem Berater).
    """

    def test_joint_meeting_of_dsb_advisor_counts_for_both(self):
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"}, title="ISEC+DS Sensibilisierung",
                                       produkt=["Informationssicherheit", "Datenschutz"])])
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_joint_meeting_of_isb_advisor_counts_for_both(self):
        snapshot = _snapshot([_meeting({"name": "Ben Sicherheit"}, produkt=["Datenschutz", "Informationssicherheit"])])
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_product_as_text_with_comma_is_understood(self):
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"}, produkt="Informationssicherheit, Datenschutz")])
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 1)

    def test_dsb_meeting_with_only_datenschutz_still_not_for_isb(self):
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"}, produkt=["Datenschutz"])])
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 0)
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)

    def test_other_product_values_keep_owner_rule(self):
        snapshot = _snapshot([_meeting({"name": "Anna Datenschutz"}, title="KI Kick-Off", produkt=["KI-Beratung"])])
        self.assertEqual(len(_meetings_for_product(snapshot, "ISB")), 0)
        self.assertEqual(len(_meetings_for_product(snapshot, "DSB")), 1)

    def test_meeting_products_mapping(self):
        self.assertEqual(_meeting_products({"Produkt": ["Informationssicherheit", "Datenschutz"]}), {"DSB", "ISB"})
        self.assertEqual(_meeting_products({"Produkt": "Datenschutz; KI-Beratung"}), {"DSB"})
        self.assertEqual(_meeting_products({"Produkt": None}), set())
        self.assertEqual(_meeting_products({}), set())

    def test_joint_annual_meeting_counts_in_isb_evaluation(self):
        meeting = _meeting({"name": "Anna Datenschutz"}, title="Jahresgespräch DS+ISEC",
                           produkt=["Datenschutz", "Informationssicherheit"])
        results = evaluate_account_contact_snapshot(_snapshot([meeting]), today=TODAY)
        by_key = {(r.project.product, r.criterion_id): r for r in results}
        isb_notes = by_key[("ISB", "18")].check.notes + by_key[("ISB", "13")].check.notes
        self.assertTrue(any("2026-10-01" in note or "01.10.2026" in note for note in isb_notes))


class EvaluationPerProductTests(unittest.TestCase):
    def _results(self, meetings):
        results = evaluate_account_contact_snapshot(_snapshot(meetings), today=TODAY)
        return {(r.project.product, r.criterion_id): r for r in results}

    def test_annual_meeting_of_dsb_only_counts_for_dsb(self):
        results = self._results([_meeting({"name": "Anna Datenschutz"})])

        dsb_contact = results[("DSB", "13")].check
        isb_contact = results[("ISB", "13")].check
        dsb_duration = results[("DSB", "18")].check
        isb_duration = results[("ISB", "18")].check

        # Für DSB ist der Termin vorhanden, für ISEC nicht
        self.assertNotEqual(dsb_contact.notes, isb_contact.notes)
        self.assertNotEqual(dsb_duration.notes, isb_duration.notes)
        self.assertTrue(any("2026-10-01" in note or "01.10.2026" in note for note in dsb_duration.notes + dsb_contact.notes))
        self.assertFalse(any("2026-10-01" in note or "01.10.2026" in note for note in isb_duration.notes + isb_contact.notes))


if __name__ == "__main__":
    unittest.main()
