"""Pure-function tests (no database)."""
from datetime import date, datetime
from decimal import Decimal as D
from unittest import TestCase

from dayclose.rules import card_variance_ok, day_bounds, line_amount, line_gst, loyalty_points, money


class RulesTests(TestCase):
    def test_day_bounds_cover_whole_day(self):
        s, e = day_bounds(date(2026, 11, 10))
        self.assertEqual(s, datetime(2026, 11, 10, 0, 0, 0))
        self.assertEqual(e, datetime(2026, 11, 11, 0, 0, 0))

    def test_line_amount_applies_discount_to_whole_line(self):
        self.assertEqual(line_amount(2, D("999.00"), D("0.00")), D("1998.00"))
        self.assertEqual(line_amount(1, D("1899.00"), D("100.00")), D("1799.00"))

    def test_gst_extracted_from_inclusive_price(self):
        self.assertEqual(line_gst(D("1998.00"), D("5.00")), D("95.14"))
        self.assertEqual(line_gst(D("1799.00"), D("12.00")), D("192.75"))

    def test_money_rounds_half_up_not_bankers(self):
        self.assertEqual(money(D("0.125")), D("0.13"))   # banker's rounding gives 0.12
        self.assertEqual(money(D("2.675")), D("2.68"))   # float round() gives 2.67
        self.assertEqual(money(D("-0.125")), D("-0.13"))  # half away from zero, like PHP

    def test_loyalty_points(self):
        self.assertEqual(loyalty_points(D("99.99")), 0)
        self.assertEqual(loyalty_points(D("100.00")), 1)
        self.assertEqual(loyalty_points(D("3797.00")), 37)
        self.assertEqual(loyalty_points(D("1500.00")), 15)
        self.assertEqual(loyalty_points(D("50000.00")), 500)
        self.assertEqual(loyalty_points(D("61980.00")), 500)   # capped
        self.assertEqual(loyalty_points(D("-250.00")), 0)

    def test_card_variance_both_directions(self):
        self.assertTrue(card_variance_ok(D("0")))
        self.assertTrue(card_variance_ok(D("1.00")))
        self.assertTrue(card_variance_ok(D("-1.00")))
        self.assertFalse(card_variance_ok(D("1.01")))
        self.assertFalse(card_variance_ok(D("-1.01")))   # PHP let this through
