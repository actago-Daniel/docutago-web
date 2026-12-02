from __future__ import annotations

import unittest

from core.qm.local_access import has_qualitago_access


class QualitagoAccessTests(unittest.TestCase):
    def test_allowed_addresses_have_access(self):
        for email in (
            "spinnler@actago.de",
            "guennewig@actago.de",
            "wiesmann@actago.de",
            "mulaj@actago.de",
        ):
            with self.subTest(email=email):
                self.assertTrue(has_qualitago_access(email))

    def test_address_matching_is_case_and_whitespace_insensitive(self):
        self.assertTrue(has_qualitago_access("  MULAJ@ACTAGO.DE  "))

    def test_unknown_or_missing_addresses_have_no_access(self):
        self.assertFalse(has_qualitago_access("andere.person@actago.de"))
        self.assertFalse(has_qualitago_access(None))

    def test_edhofer_has_no_access(self):
        # Seit 28.10.2026 nicht mehr freigeschaltet (nur noch Entwicklung: mulaj@).
        self.assertFalse(has_qualitago_access("edhofer@actago.de"))


if __name__ == "__main__":
    unittest.main()
