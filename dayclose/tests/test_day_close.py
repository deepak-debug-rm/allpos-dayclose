"""Database tests: business rules + every bug fixed. Run: python manage.py test"""
from datetime import date, datetime
from decimal import Decimal as D
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from dayclose.management.commands.load_sample_data import load_sample_data
from dayclose.models import (
    Bill, BillItem, BillTender, DayClose, FinInterface, Loyalty, Store,
)
from dayclose.services import (
    AlreadyClosed, BadBillData, CardVarianceTooHigh, HeldBillsExist, InvalidInput,
    StoreNotFound, close_day,
)
from django.conf import settings

DAY = date(2026, 11, 10)


def make_bill(no, when, *, status="C", bill_type="SALE", mobile="", net="1000.00",
              tenders=(("CASH", "1000.00"),), items=(("SKU", 1, "1000.00", "0.00", "5.00"),),
              store="S01"):
    b = Bill.objects.create(bill_no=no, store_id=store, bill_datetime=when, status=status,
                            bill_type=bill_type, customer_mobile=mobile, net_amount=D(net))
    for t, amt in tenders:
        BillTender.objects.create(bill=b, tender_type=t, amount=D(amt))
    for sku, qty, mrp, disc, rate in items:
        BillItem.objects.create(bill=b, sku=sku, qty=qty, mrp=D(mrp), discount=D(disc),
                                gst_rate=D(rate))
    return b


class Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("manager", password="pw")
        Store.objects.create(store_code="S01", store_name="Test store")


class SampleDataTests(TestCase):
    """The exact brief scenario: S01, 2026-11-10, card machine 44797.00."""

    def setUp(self):
        self.user = get_user_model().objects.create_user("manager", password="pw")
        load_sample_data(settings.BASE_DIR / "sample_data")
        self.r = close_day("S01", DAY, D("44797.00"), self.user)

    def test_tender_totals(self):
        self.assertEqual(self.r.cash_total, D("1797.00"))
        self.assertEqual(self.r.card_total, D("44797.00"))
        self.assertEqual(self.r.upi_total, D("25878.00"))

    def test_sales_and_gst(self):
        self.assertEqual(self.r.sales_incl_gst, D("72472.00"))
        self.assertEqual(self.r.gst_total, D("7402.12"))
        self.assertEqual(self.r.sales_excl_gst, D("65069.88"))

    def test_loyalty(self):
        self.assertEqual(self.r.loyalty_points_given, {"9840011111": 37, "9840033333": 500})
        self.assertEqual(Loyalty.objects.get(pk="9840011111").points, 157)
        self.assertEqual(Loyalty.objects.get(pk="9840033333").points, 540)   # 40 + capped 500
        self.assertEqual(self.r.loyalty_skipped, {"9840022222": 38})          # not in loyalty table
        self.assertFalse(Loyalty.objects.filter(pk="9840022222").exists())

    def test_finance_rows(self):
        rows = {f.gl_type: f.amount for f in FinInterface.objects.filter(business_date=DAY)}
        self.assertEqual(rows, {"CASH": D("1797.00"), "CARD": D("44797.00"),
                                "UPI": D("25878.00"), "SALES": D("65069.88"), "GST": D("7402.12")})
        self.assertEqual(FinInterface.objects.count(), 5)

    def test_day_close_row(self):
        dc = DayClose.objects.get()
        self.assertEqual((dc.store_id, dc.business_date, dc.closed_by), ("S01", DAY, "manager"))
        self.assertEqual(dc.variance, D("0.00"))

    def test_finance_rows_reconcile_to_tenders(self):
        self.assertEqual(self.r.sales_excl_gst + self.r.gst_total,
                         self.r.cash_total + self.r.card_total + self.r.upi_total)


class BusinessRuleTests(Base):
    def test_bug_date_filter_uses_whole_day(self):
        """PHP used BETWEEN 'date' AND 'date' (= midnight only) so it matched nothing."""
        make_bill("A", datetime(2026, 11, 10, 0, 0, 0), tenders=[("CARD", "1000.00")])
        make_bill("B", datetime(2026, 11, 10, 23, 59, 59), tenders=[("CARD", "1000.00")])
        make_bill("C", datetime(2026, 11, 11, 0, 0, 0), tenders=[("CARD", "1000.00")])  # next day
        make_bill("D", datetime(2026, 11, 9, 23, 59, 59), tenders=[("CARD", "1000.00")])  # prev day
        r = close_day("S01", DAY, D("2000.00"), self.user)
        self.assertEqual(r.card_total, D("2000.00"))

    def test_held_bill_blocks_close_and_changes_nothing(self):
        make_bill("H1", datetime(2026, 11, 10, 12), status="H")
        with self.assertRaises(HeldBillsExist):
            close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(DayClose.objects.count(), 0)
        self.assertEqual(FinInterface.objects.count(), 0)

    def test_held_bill_on_another_day_does_not_block(self):
        make_bill("H1", datetime(2026, 11, 11, 9), status="H")
        close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(DayClose.objects.count(), 1)

    def test_voided_bills_ignored(self):
        make_bill("V1", datetime(2026, 11, 10, 12), status="V", tenders=[("CARD", "5000.00")],
                  mobile="9000000001")
        Loyalty.objects.create(customer_mobile="9000000001", points=0)
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(r.card_total, D("0"))
        self.assertEqual(Loyalty.objects.get(pk="9000000001").points, 0)

    def test_other_store_ignored(self):
        Store.objects.create(store_code="S02")
        make_bill("X", datetime(2026, 11, 10, 12), store="S02", tenders=[("CASH", "700.00")])
        self.assertEqual(close_day("S01", DAY, D("0"), self.user).cash_total, D("0"))

    def test_refund_reduces_tenders_sales_and_gst(self):
        make_bill("S", datetime(2026, 11, 10, 10), net="1050.00",
                  tenders=[("CASH", "1050.00")], items=[("A", 1, "1050.00", "0.00", "5.00")])
        make_bill("R", datetime(2026, 11, 10, 11), bill_type="REFUND", net="525.00",
                  tenders=[("CASH", "525.00")], items=[("A", 1, "525.00", "0.00", "5.00")])
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(r.cash_total, D("525.00"))
        self.assertEqual(r.sales_incl_gst, D("525.00"))
        self.assertEqual(r.gst_total, D("25.00"))
        self.assertEqual(r.sales_excl_gst, D("500.00"))

    def test_gst_is_per_line_with_discount(self):
        make_bill("G", datetime(2026, 11, 10, 10), net="1799.00", tenders=[("CASH", "1799.00")],
                  items=[("J", 1, "1899.00", "100.00", "12.00")])
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(r.gst_total, D("192.75"))

    def test_gst_uses_decimal_half_up(self):
        # 10.50 incl @5% -> GST 0.50 ; 2.67 incl @5% -> 0.1271 -> 0.13
        make_bill("G", datetime(2026, 11, 10, 10), net="2.67", tenders=[("CASH", "2.67")],
                  items=[("J", 1, "2.67", "0.00", "5.00")])
        self.assertEqual(close_day("S01", DAY, D("0"), self.user).gst_total, D("0.13"))


class CardCheckTests(Base):
    def _day(self, card="1000.00"):
        make_bill("C1", datetime(2026, 11, 10, 10), tenders=[("CARD", card)], net=card,
                  items=[("A", 1, card, "0.00", "5.00")])

    def test_within_tolerance_both_directions(self):
        self._day()
        close_day("S01", DAY, D("999.00"), self.user)           # POS +1.00 -> ok

    def test_pos_lower_than_slip_within_tolerance(self):
        self._day()
        close_day("S01", DAY, D("1001.00"), self.user)          # POS -1.00 -> ok

    def test_pos_too_high_rejected(self):
        self._day()
        with self.assertRaises(CardVarianceTooHigh):
            close_day("S01", DAY, D("998.99"), self.user)
        self.assertEqual(DayClose.objects.count(), 0)

    def test_bug_pos_too_low_rejected(self):
        """PHP only checked variance > 1, so a big shortfall vs the slip passed silently."""
        self._day()
        with self.assertRaises(CardVarianceTooHigh):
            close_day("S01", DAY, D("1001.01"), self.user)
        self.assertEqual(DayClose.objects.count(), 0)


class LoyaltyTests(Base):
    def setUp(self):
        super().setUp()
        Loyalty.objects.create(customer_mobile="9111111111", points=10)

    def test_floor_cap_and_sales_only(self):
        make_bill("L1", datetime(2026, 11, 10, 10), mobile="9111111111", net="1999.99",
                  tenders=[("CASH", "1999.99")], items=[("A", 1, "1999.99", "0", "5")])      # 19
        make_bill("L2", datetime(2026, 11, 10, 11), mobile="9111111111", net="80000.00",
                  tenders=[("CASH", "80000.00")], items=[("A", 1, "80000.00", "0", "5")])    # cap 500
        make_bill("L3", datetime(2026, 11, 10, 12), mobile="9111111111", bill_type="REFUND",
                  net="5000.00", tenders=[("CASH", "5000.00")],
                  items=[("A", 1, "5000.00", "0", "5")])                                      # none
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(Loyalty.objects.get(pk="9111111111").points, 10 + 19 + 500)
        self.assertEqual(r.loyalty_points_given, {"9111111111": 519})

    def test_bills_without_mobile_give_no_points(self):
        make_bill("L1", datetime(2026, 11, 10, 10), mobile="", net="5000.00",
                  tenders=[("CASH", "5000.00")], items=[("A", 1, "5000.00", "0", "5")])
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(r.loyalty_points_given, {})

    def test_unknown_loyalty_customer_is_reported_not_silently_lost(self):
        make_bill("L1", datetime(2026, 11, 10, 10), mobile="9222222222", net="1000.00")
        r = close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(r.loyalty_skipped, {"9222222222": 10})
        self.assertFalse(Loyalty.objects.filter(pk="9222222222").exists())


class SafetyFixTests(Base):
    def test_bug_cannot_close_same_day_twice(self):
        """PHP had no check: 2nd click doubled loyalty points and finance rows."""
        Loyalty.objects.create(customer_mobile="9333333333", points=0)
        make_bill("L1", datetime(2026, 11, 10, 10), mobile="9333333333", net="1000.00")
        close_day("S01", DAY, D("0"), self.user)
        with self.assertRaises(AlreadyClosed):
            close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(Loyalty.objects.get(pk="9333333333").points, 10)
        self.assertEqual(FinInterface.objects.count(), 5)
        self.assertEqual(DayClose.objects.count(), 1)

    def test_different_days_can_both_close(self):
        close_day("S01", DAY, D("0"), self.user)
        close_day("S01", date(2026, 11, 11), D("0"), self.user)
        self.assertEqual(DayClose.objects.count(), 2)

    def test_bug_failure_midway_rolls_everything_back(self):
        """PHP had no transaction: a failure after loyalty left points given but day not closed."""
        Loyalty.objects.create(customer_mobile="9444444444", points=5)
        make_bill("L1", datetime(2026, 11, 10, 10), mobile="9444444444", net="1000.00")
        with mock.patch("dayclose.services.FinInterface.objects.bulk_create",
                        side_effect=RuntimeError("db went away")):
            with self.assertRaises(RuntimeError):
                close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(Loyalty.objects.get(pk="9444444444").points, 5)
        self.assertEqual(DayClose.objects.count(), 0)
        self.assertEqual(FinInterface.objects.count(), 0)
        close_day("S01", DAY, D("0"), self.user)       # can be retried cleanly
        self.assertEqual(Loyalty.objects.get(pk="9444444444").points, 15)

    def test_bug_unknown_tender_type_is_rejected(self):
        """PHP silently ignored e.g. WALLET, so finance would be short of the real takings."""
        make_bill("W", datetime(2026, 11, 10, 10), tenders=[("WALLET", "1000.00")])
        with self.assertRaises(BadBillData):
            close_day("S01", DAY, D("0"), self.user)
        self.assertEqual(DayClose.objects.count(), 0)

    def test_unknown_bill_type_is_rejected(self):
        make_bill("W", datetime(2026, 11, 10, 10), bill_type="EXCHANGE")
        with self.assertRaises(BadBillData):
            close_day("S01", DAY, D("0"), self.user)

    def test_store_must_exist(self):
        with self.assertRaises(StoreNotFound):
            close_day("NOPE", DAY, D("0"), self.user)

    def test_bug_sql_injection_string_is_just_an_unknown_store(self):
        with self.assertRaises(StoreNotFound):
            close_day("S01' OR '1'='1", DAY, D("0"), self.user)
        self.assertEqual(Store.objects.count(), 1)

    def test_input_validation(self):
        for args in [("", DAY, "0"), ("S01", "2026-11-10", "0"),
                     ("S01", DAY, "abc"), ("S01", DAY, "-5"), ("S01", DAY, "NaN")]:
            with self.subTest(args=args), self.assertRaises(InvalidInput):
                close_day(args[0], args[1], args[2], self.user)
        with self.assertRaises(InvalidInput):
            close_day("S01", DAY, "0", "")           # no user

    def test_finance_rows_sum_to_tenders(self):
        make_bill("S", datetime(2026, 11, 10, 10), net="1799.00",
                  tenders=[("CASH", "1000.00"), ("UPI", "799.00")],
                  items=[("J", 1, "1899.00", "100.00", "12.00")])
        r = close_day("S01", DAY, D("0"), self.user)
        f = dict(r.finance_rows)
        self.assertEqual(f["SALES"] + f["GST"], f["CASH"] + f["CARD"] + f["UPI"])


class ApiTests(Base):
    url = "/api/day-close/"

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        make_bill("L1", datetime(2026, 11, 10, 10), tenders=[("CARD", "1000.00")],
                  items=[("A", 1, "1000.00", "0", "5")])
        self.body = {"store_code": "S01", "business_date": "2026-11-10",
                     "machine_card_total": "1000.00"}

    def test_requires_login(self):
        r = self.client.post(self.url, self.body, format="json")
        self.assertIn(r.status_code, (401, 403))
        self.assertEqual(DayClose.objects.count(), 0)

    def test_success_uses_logged_in_user_not_request_body(self):
        self.client.force_authenticate(self.user)
        self.body["user"] = "someone-else"
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["message"], "Day closed successfully")
        self.assertEqual(r.json()["card_total"], "1000.00")
        self.assertEqual(DayClose.objects.get().closed_by, "manager")

    def test_second_close_is_409(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.url, self.body, format="json")
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"], "already_closed")

    def test_card_variance_is_422(self):
        self.client.force_authenticate(self.user)
        self.body["machine_card_total"] = "1500.00"
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"], "card_variance_too_high")

    def test_held_bills_is_422(self):
        make_bill("H", datetime(2026, 11, 10, 12), status="H")
        self.client.force_authenticate(self.user)
        r = self.client.post(self.url, self.body, format="json")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"], "held_bills")

    def test_unknown_store_is_404(self):
        self.client.force_authenticate(self.user)
        self.body["store_code"] = "ZZ"
        self.assertEqual(self.client.post(self.url, self.body, format="json").status_code, 404)

    def test_bad_payloads_are_400(self):
        self.client.force_authenticate(self.user)
        for patch in ({"business_date": "10-11-2026"}, {"machine_card_total": "-1"},
                      {"machine_card_total": "abc"}, {"store_code": ""}):
            with self.subTest(patch=patch):
                r = self.client.post(self.url, {**self.body, **patch}, format="json")
                self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url, {}, format="json")
        self.assertEqual(r.status_code, 400)
