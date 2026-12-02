from __future__ import annotations

import unittest

from core.qm.advisor_dashboard import (
    DEFAULT_ADVISOR_ROLES,
    AdvisorRunSummary,
    advisor_role_for_name,
    filter_summaries_by_role,
    parse_role_list,
)


def _summary(name: str) -> AdvisorRunSummary:
    return AdvisorRunSummary(name, 1, 0, 1, 1, 3, 2, 1, 0, 0)


ROLES = {
    "unterberg": "Beratung",
    "pirngadi": "Beratung",
    "limbrunner": "Bereichsleitung",
    "sturm": "IT-Leitung",
    "schmidt": "Vertrieb-Innendienst",
}


class AdvisorRoleFilterTests(unittest.TestCase):
    def test_parse_role_list_trims_and_deduplicates(self):
        self.assertEqual(parse_role_list(" Beratung, Bereichsleitung ;beratung,, "), ("Beratung", "Bereichsleitung"))
        self.assertEqual(parse_role_list(""), ())
        self.assertEqual(parse_role_list(["IT", "IT "]), ("IT",))

    def test_role_lookup_by_full_or_last_name(self):
        self.assertEqual(advisor_role_for_name("Nick Unterberg", ROLES), "Beratung")
        self.assertEqual(advisor_role_for_name("Limbrunner", ROLES), "Bereichsleitung")
        self.assertIsNone(advisor_role_for_name("Ehemaliger Berater", ROLES))

    def test_non_advisors_and_former_users_are_hidden(self):
        summaries = (
            _summary("Nicht zugeordnet"),
            _summary("Nick Unterberg"),
            _summary("Thomas Sturm"),
            _summary("Stefanie Schmidt"),
            _summary("Ulrich Limbrunner"),
            _summary("Ehemaliger Berater"),
        )
        visible, hidden = filter_summaries_by_role(summaries, ROLES, DEFAULT_ADVISOR_ROLES)
        self.assertEqual(
            [item.advisor_name for item in visible],
            ["Nicht zugeordnet", "Nick Unterberg", "Ulrich Limbrunner"],
        )
        self.assertEqual(
            [item.advisor_name for item in hidden],
            ["Thomas Sturm", "Stefanie Schmidt", "Ehemaliger Berater"],
        )

    def test_without_role_information_nothing_is_hidden(self):
        summaries = (_summary("Thomas Sturm"), _summary("Nicht zugeordnet"))
        visible, hidden = filter_summaries_by_role(summaries, {}, DEFAULT_ADVISOR_ROLES)
        self.assertEqual(len(visible), 2)
        self.assertEqual(hidden, ())

    def test_role_comparison_ignores_case(self):
        visible, hidden = filter_summaries_by_role(
            (_summary("Nick Unterberg"),), {"unterberg": "BERATUNG"}, ("beratung",)
        )
        self.assertEqual(len(visible), 1)
        self.assertEqual(hidden, ())


if __name__ == "__main__":
    unittest.main()


class CompleteRowsWithAdvisorUsersTests(unittest.TestCase):
    def test_role_user_without_assignments_gets_zero_row(self):
        from core.qm.advisor_dashboard import complete_rows_with_advisor_users

        rows = (("Max Fischer", 3, 1),)
        names = {"fischer": "Max Fischer", "wiesmann": "Andreas Wiesmann", "muster": "Ida Muster"}
        roles = {"fischer": "Beratung", "wiesmann": "Bereichsleitung", "muster": "IT"}
        completed = complete_rows_with_advisor_users(rows, names, roles)
        self.assertEqual(
            completed,
            (("Andreas Wiesmann", 0, 0), ("Max Fischer", 3, 1)),
        )

    def test_without_roles_rows_stay_unchanged_but_sorted(self):
        from core.qm.advisor_dashboard import complete_rows_with_advisor_users

        rows = (("Sturm", 1, 0), ("Aminzada", 2, 2))
        self.assertEqual(
            complete_rows_with_advisor_users(rows, {}, {}),
            (("Aminzada", 2, 2), ("Sturm", 1, 0)),
        )

    def test_last_name_only_rows_are_not_duplicated(self):
        from core.qm.advisor_dashboard import complete_rows_with_advisor_users

        rows = (("Wiesmann", 4, 0),)
        completed = complete_rows_with_advisor_users(
            rows, {"wiesmann": "Andreas Wiesmann"}, {"wiesmann": "Bereichsleitung"}
        )
        self.assertEqual(completed, (("Wiesmann", 4, 0),))
