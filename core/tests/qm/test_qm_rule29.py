from __future__ import annotations

import unittest
from datetime import date

from core.qm.criteria import TrafficLight, evaluate_customer_facilities


class CustomerFacilitiesRuleTests(unittest.TestCase):
    def test_communal_customer_needs_three_facilities(self):
        result = evaluate_customer_facilities(
            customer_type="Kommune", facility_count=2,
            closing_date="2026-08-01", today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.workdays_since_contact, 3)

    def test_private_customer_needs_one_facility(self):
        result = evaluate_customer_facilities(
            customer_type="Unternehmen", facility_count=0,
            closing_date="2026-07-28", today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.ORANGE)

    def test_required_facilities_are_green(self):
        result = evaluate_customer_facilities(
            customer_type="Caritasverband", facility_count=3,
            closing_date="2026-01-01", today=date(2026, 8, 5),
        )
        self.assertEqual(result.traffic_light, TrafficLight.GREEN)
        self.assertEqual(result.workdays_since_contact, 0)

    def test_other_customer_types_are_not_evaluated(self):
        result = evaluate_customer_facilities(
            customer_type="Stiftung", facility_count=0,
            closing_date="2026-01-01", today=date(2026, 8, 5),
        )
        self.assertIsNone(result.traffic_light)


if __name__ == "__main__":
    unittest.main()
