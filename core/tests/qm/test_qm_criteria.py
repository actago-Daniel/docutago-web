from __future__ import annotations

import unittest
from datetime import date, timedelta

from core.qm.criteria import (
    REGULAR_CUSTOMER_CONTACT,
    ContactCheckResult,
    TrafficLight,
    count_workdays,
    evaluate_initial_meeting_duration,
    format_measurement,
    evaluate_initial_phone_call,
    evaluate_first_annual_meeting,
    evaluate_regular_annual_meeting,
    evaluate_annual_meeting_duration,
    evaluate_kickoff_gap_task,
    evaluate_regular_customer_contact,
    select_relevant_sales_projects,
)


class SalesProjectSelectionTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def select(self, *deals):
        return select_relevant_sales_projects(deals, today=self.TODAY)

    def test_one_won_dsb_or_isb_project_is_enough(self):
        dsb = self.select({
            "id": "dsb-1",
            "Produkt": "DSB",
            "Stage": "gewonnen",
            "Closing_Date": "2026-01-15",
        })
        isb = self.select({
            "id": "isb-1",
            "Produkt": "ISB",
            "Stage": "gewonnen",
            "Closing_Date": "2026-02-20",
        })

        self.assertTrue(dsb.eligible)
        self.assertEqual(dsb.products, ("DSB",))
        self.assertEqual(dsb.projects[0].id, "dsb-1")
        self.assertEqual(dsb.projects[0].closing_date, date(2026, 1, 15))
        self.assertTrue(isb.eligible)
        self.assertEqual(isb.products, ("ISB",))

    def test_other_products_and_stages_are_ignored(self):
        result = self.select(
            {"Produkt": "LSI", "Stage": "gewonnen"},
            {"Produkt": "DSB", "Stage": "Abgeschlossen, verloren"},
        )

        self.assertFalse(result.eligible)
        self.assertEqual(result.products, ())

    def test_cancelled_project_uses_gekuendigt_zum_first(self):
        result = self.select({
            "Produkt": "DSB",
            "Stage": "Vertrag gekündigt",
            "gek_ndigt_zum": "2026-08-02",
            "Vertragsende": "2026-12-31",
        })

        self.assertFalse(result.eligible)

    def test_cancelled_project_falls_back_to_vertragsende(self):
        result = self.select({
            "Produkt": "ISB",
            "Stage": "Vertrag gekündigt",
            "gek_ndigt_zum": "",
            "Vertragsende": "2026-12-31",
        })

        self.assertTrue(result.eligible)
        self.assertEqual(result.products, ("ISB",))

    def test_cancelled_project_with_both_dates_empty_is_kept_and_noted(self):
        result = self.select({
            "id": "4711",
            "Produkt": "DSB",
            "Stage": "Vertrag gekündigt",
            "gek_ndigt_zum": None,
            "Vertragsende": "",
        })

        self.assertTrue(result.eligible)
        self.assertEqual(result.products, ("DSB",))
        self.assertEqual(len(result.projects), 1)
        self.assertEqual(len(result.projects[0].notes), 1)
        self.assertEqual(len(result.notes), 1)
        self.assertIn("4711", result.notes[0])
        self.assertIn("weiterhin berücksichtigt", result.notes[0])

    def test_end_date_reached_today_is_not_active(self):
        result = self.select({
            "Produkt": "DSB",
            "Stage": "Vertrag gekündigt",
            "gek_ndigt_zum": "2026-08-03",
        })

        self.assertFalse(result.eligible)

    def test_both_products_are_reported_in_stable_order(self):
        result = self.select(
            {"Produkt": "ISB", "Stage": "gewonnen"},
            {"Produkt": "DSB", "Stage": "gewonnen"},
        )

        self.assertEqual(result.products, ("DSB", "ISB"))

    def test_multiple_projects_of_same_product_remain_separate(self):
        result = self.select(
            {
                "id": "dsb-old",
                "Produkt": "DSB",
                "Stage": "gewonnen",
                "Closing_Date": "2025-01-01",
            },
            {
                "id": "dsb-new",
                "Produkt": "DSB",
                "Stage": "gewonnen",
                "Closing_Date": "2026-01-01",
            },
        )

        self.assertEqual(result.products, ("DSB",))
        self.assertEqual([project.id for project in result.projects], ["dsb-old", "dsb-new"])


class CriterionDefinitionTests(unittest.TestCase):
    def test_regular_customer_contact_thresholds_match_requirements(self):
        criterion = REGULAR_CUSTOMER_CONTACT

        self.assertEqual(criterion.id, "13")
        self.assertEqual(criterion.source, "CRM")
        self.assertEqual(criterion.orange_after_workdays, 50)
        self.assertEqual(criterion.red_after_workdays, 60)
        self.assertEqual(criterion.escalation_after_workdays, 70)


class InitialPhoneCallTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_timely_phone_call_with_twenty_minutes_is_green(self):
        result = evaluate_initial_phone_call(
            ({
                "Call_Start_Time": "2026-07-20T09:00:00+02:00",
                "Call_Duration": "00:20",
                "Call_Status": "Completed",
                "Owner": {"name": "Müller"},
            },),
            closing_date="2026-07-27",
            today=self.TODAY,
            advisor_name="Müller",
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_source, "Call")
        self.assertEqual(result.workdays_since_contact, 0)

    def test_phone_call_with_too_short_duration_is_not_accepted(self):
        result = evaluate_initial_phone_call(
            ({
                "Call_Start_Time": "2026-08-03T09:00:00+02:00",
                "Call_Duration": "00:15",
                "Call_Status": "Completed",
                "Owner": {"name": "Müller"},
            },),
            closing_date="2026-08-05",
            today=self.TODAY,
            advisor_name="Müller",
        )

        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertEqual(result.reference_source, "Closing_Date")
        self.assertIn("20 Minuten", result.notes[0])

    def test_missing_phone_call_escalates_on_project_start(self):
        result = evaluate_initial_phone_call(
            (), closing_date="2026-08-03", today=self.TODAY, advisor_name="Müller",
        )

        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)
        self.assertIn("Kein Call", result.notes[0])

    def test_call_of_a_different_advisor_does_not_count(self):
        result = evaluate_initial_phone_call(
            ({
                "Call_Start_Time": "2026-07-20T09:00:00+02:00",
                "Call_Duration": "00:30",
                "Call_Status": "Completed",
                "Owner": {"name": "DSB-Berater"},
            },),
            closing_date="2026-07-27",
            today=self.TODAY,
            advisor_name="ISB-Berater",
        )

        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)
        self.assertIn("zuständigen Beraters", result.notes[0])

    def test_completed_call_after_project_start_is_green(self):
        result = evaluate_initial_phone_call(
            ({
                "Call_Start_Time": "2026-08-03T09:00:00+02:00",
                "Call_Duration": "00:25",
                "Call_Status": "Completed",
                "Owner": {"name": "Müller"},
            },),
            closing_date="2026-06-29",
            today=self.TODAY,
            advisor_name="Müller",
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertTrue(any("Verspätet erfüllt" in note for note in result.notes))


class InitialMeetingDurationTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_six_hour_kickoff_gap_meeting_is_green(self):
        result = evaluate_initial_meeting_duration(
            ({
                "Event_Title": "Kick-Off + GAP-Analyse",
                "Start_DateTime": "2026-07-01T09:00:00+02:00",
                "End_DateTime": "2026-07-01T15:00:00+02:00",
            },),
            today=self.TODAY,
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_short_kickoff_gap_meeting_is_red(self):
        result = evaluate_initial_meeting_duration(
            ({
                "Event_Title": "Kick-Off und GAP-Analyse",
                "Start_DateTime": "2026-07-01T09:00:00+02:00",
                "End_DateTime": "2026-07-01T11:00:00+02:00",
            },),
            today=self.TODAY,
        )

        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertIn("2 Std. statt mindestens 6 Std.", result.notes[0])


class FirstAnnualMeetingTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_annual_meeting_after_presentation_is_green(self):
        result = evaluate_first_annual_meeting(
            (
                {"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2025-08-01T10:00:00+02:00"},
                {"Event_Title": "Jahresgespräch", "Start_DateTime": "2026-07-31T10:00:00+02:00"},
            ),
            today=self.TODAY,
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertTrue(any("Verspätet erfüllt" in note for note in result.notes))

    def test_missing_annual_meeting_escalates_after_260_workdays(self):
        result = evaluate_first_annual_meeting(
            ({"Event_Title": "Ergebnispräsentation", "Start_DateTime": "2025-07-01T10:00:00+02:00"},),
            today=self.TODAY,
        )

        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)


class RegularAnnualMeetingTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_recent_annual_meeting_is_green(self):
        result = evaluate_regular_annual_meeting(
            ({"Event_Title": "Jahresgespräch", "Start_DateTime": "2026-07-31T10:00:00+02:00"},),
            today=self.TODAY,
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_short_annual_meeting_is_red(self):
        result = evaluate_annual_meeting_duration(
            ({
                "Event_Title": "Jahresgespräch",
                "Start_DateTime": "2026-07-31T10:00:00+02:00",
                "End_DateTime": "2026-07-31T11:30:00+02:00",
            },),
            today=self.TODAY,
        )
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertIn("1 Std. 30 Min.", result.notes[0])

    def test_late_follow_up_annual_meeting_is_green_with_note(self):
        result = evaluate_regular_annual_meeting(
            (
                {"Event_Title": "Jahresgespräch", "Start_DateTime": "2025-07-01T10:00:00+02:00"},
                {"Event_Title": "Jahresgespräch", "Start_DateTime": "2026-08-03T10:00:00+02:00"},
            ),
            today=self.TODAY,
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertTrue(any("Verspätet erfüllt" in note for note in result.notes))


class RegularCustomerContactTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_workdays_are_monday_to_friday_without_holidays(self):
        friday = date(2026, 7, 31)

        self.assertEqual(count_workdays(friday, self.TODAY), 1)
        self.assertEqual(count_workdays(self.TODAY, self.TODAY), 0)

    def test_every_past_meeting_counts_and_latest_is_used(self):
        result = evaluate_regular_customer_contact(
            [
                {
                    "Start_DateTime": "2026-07-01T08:00:00+02:00",
                    "Event_Title": "Beliebiger Titel",
                    "Produkt": "Anderes Produkt",
                },
                {
                    "Start_DateTime": "2026-07-31T17:00:00+02:00",
                    "Meeting_Venue__s": "Online",
                },
                {"Start_DateTime": "2026-08-10T09:00:00+02:00"},
            ],
            today=self.TODAY,
        )

        self.assertEqual(result.last_meeting_date, date(2026, 7, 31))
        self.assertEqual(result.reference_date, date(2026, 7, 31))
        self.assertEqual(result.reference_source, "Meeting")
        self.assertEqual(result.workdays_since_contact, 1)
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)

    def test_thresholds_change_only_after_50_60_and_70_workdays(self):
        for workdays, expected in (
            (50, TrafficLight.GREEN),
            (51, TrafficLight.ORANGE),
            (60, TrafficLight.ORANGE),
            (61, TrafficLight.RED),
            (70, TrafficLight.RED),
            (71, TrafficLight.ESCALATION),
        ):
            meeting_date = self._subtract_workdays(self.TODAY, workdays)
            result = evaluate_regular_customer_contact(
                [{"Start_DateTime": meeting_date.isoformat()}],
                today=self.TODAY,
            )
            self.assertEqual(result.workdays_since_contact, workdays)
            self.assertEqual(result.traffic_light, expected)

    def test_missing_meeting_is_evaluated_from_project_closing_date(self):
        result = evaluate_regular_customer_contact(
            [{"Start_DateTime": "2026-08-10T09:00:00+02:00"}],
            closing_date="2026-05-01",
            today=self.TODAY,
        )

        self.assertIsNone(result.last_meeting_date)
        self.assertEqual(result.reference_date, date(2026, 5, 1))
        self.assertEqual(result.reference_source, "Closing_Date")
        self.assertGreater(result.workdays_since_contact, 60)
        self.assertEqual(result.traffic_light, TrafficLight.RED)
        self.assertEqual(result.notes, ("Kein Meeting vorhanden; Bewertung ab Closing_Date.",))

    def test_missing_meeting_and_closing_date_cannot_be_assessed(self):
        result = evaluate_regular_customer_contact([], today=self.TODAY)

        self.assertIsNone(result.reference_date)
        self.assertIsNone(result.traffic_light)
        self.assertEqual(result.notes, ("Kein Meeting und kein Closing_Date vorhanden",))

    @staticmethod
    def _subtract_workdays(end_date: date, amount: int) -> date:
        current = end_date
        remaining = amount
        while remaining:
            current -= timedelta(days=1)
            if current.weekday() < 5:
                remaining -= 1
        return current


class KickoffGapTaskTests(unittest.TestCase):
    TODAY = date(2026, 8, 3)

    def test_completed_kickoff_and_gap_tasks_are_green(self):
        result = evaluate_kickoff_gap_task(
            (
                {"name": "Kick-Off durchführen", "completed": True},
                {"name": "GAP-Analyse durchführen", "completed": True},
            ),
            closing_date="2026-07-01",
            today=self.TODAY,
            project_id="123456789",
        )

        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.reference_source, "Projects-Aufgaben")
        self.assertEqual(result.workdays_since_contact, 0)

    def test_missing_kickoff_gap_tasks_use_project_start(self):
        result = evaluate_kickoff_gap_task(
            (),
            closing_date="2026-07-01",
            today=self.TODAY,
            project_id="123456789",
        )

        self.assertEqual(result.reference_source, "Closing_Date")
        self.assertEqual(result.traffic_light, TrafficLight.ESCALATION)
        self.assertIn("Fehlender erledigter Nachweis", result.notes[0])



class MeasurementTests(unittest.TestCase):
    def test_duration_rules_expose_minutes(self):
        result = evaluate_initial_meeting_duration(
            ({
                "Event_Title": "Kick-Off + GAP-Analyse",
                "Start_DateTime": "2026-07-01T09:00:00+02:00",
                "End_DateTime": "2026-07-01T16:30:00+02:00",
            },),
            today=date(2026, 8, 3),
        )
        self.assertEqual(result.measurement(), (450, "Min."))
        self.assertEqual(format_measurement(*result.measurement()), "7 Std. 30 Min.")
        self.assertIn("7 Std. 30 Min.", result.notes[0])

    def test_longest_meeting_is_rated(self):
        result = evaluate_initial_meeting_duration(
            (
                {
                    "Event_Title": "Kick-Off + GAP-Analyse",
                    "Start_DateTime": "2026-07-01T09:00:00+02:00",
                    "End_DateTime": "2026-07-01T10:00:00+02:00",
                },
                {
                    "Event_Title": "Kick-Off + GAP-Analyse",
                    "Start_DateTime": "2026-07-08T09:00:00+02:00",
                    "End_DateTime": "2026-07-08T15:00:00+02:00",
                },
            ),
            today=date(2026, 8, 3),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.measurement(), (360, "Min."))
        self.assertIn("längstes gewertet", result.notes[0])

    def test_workday_rules_expose_workdays_only_with_reference(self):
        with_reference = ContactCheckResult(None, date(2026, 7, 1), "Meeting", 12, TrafficLight.ORANGE, ())
        self.assertEqual(with_reference.measurement(), (12, "Werktage"))
        placeholder = ContactCheckResult(None, None, "my.actago", 0, TrafficLight.GREEN, ())
        self.assertIsNone(placeholder.measurement())

if __name__ == "__main__":
    unittest.main()
