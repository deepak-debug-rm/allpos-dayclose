"""close_day(): the Django/Python version of day_close.php.

Steps (same order as the PHP):
  1 held-bill check   2 tender totals   3 sales + GST   4 card check
  5 loyalty points    6 mark day closed 7 finance rows
Everything runs in ONE database transaction, so either the whole day closes
or nothing changes.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Bill, BillItem, BillTender, DayClose, FinInterface, Loyalty, Store
from .rules import (
    card_variance_ok,
    day_bounds,
    line_amount,
    line_gst,
    loyalty_points,
    money,
)

ZERO = Decimal("0.00")
KNOWN_TENDERS = ("CASH", "CARD", "UPI")


class DayCloseError(Exception):
    """Base class. `code` is a stable machine-readable reason."""
    code = "day_close_error"

    def __init__(self, message, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra


class InvalidInput(DayCloseError):
    code = "invalid_input"


class StoreNotFound(DayCloseError):
    code = "store_not_found"


class HeldBillsExist(DayCloseError):
    code = "held_bills"


class CardVarianceTooHigh(DayCloseError):
    code = "card_variance_too_high"


class AlreadyClosed(DayCloseError):
    code = "already_closed"


class BadBillData(DayCloseError):
    code = "bad_bill_data"


@dataclass
class DayCloseResult:
    store_code: str
    business_date: date
    cash_total: Decimal
    card_total: Decimal
    upi_total: Decimal
    sales_incl_gst: Decimal
    sales_excl_gst: Decimal
    gst_total: Decimal
    machine_card_total: Decimal
    variance: Decimal
    loyalty_points_given: dict = field(default_factory=dict)      # mobile -> points
    loyalty_skipped: dict = field(default_factory=dict)           # mobile -> points not given
    finance_rows: list = field(default_factory=list)              # [(gl_type, amount)]

    @property
    def total_loyalty_points(self):
        return sum(self.loyalty_points_given.values())


def _to_decimal(value, name):
    try:
        d = Decimal(str(value))
    except Exception:
        raise InvalidInput(f"{name} must be a number")
    if not d.is_finite():
        raise InvalidInput(f"{name} must be a number")
    return d


def close_day(store_code, business_date, machine_card_total, user):
    # ---- input validation (the PHP trusted $_POST blindly) -------------------
    store_code = (store_code or "").strip()
    if not store_code:
        raise InvalidInput("store_code is required")
    if not isinstance(business_date, date):
        raise InvalidInput("business_date must be a date")
    machine_card_total = _to_decimal(machine_card_total, "machine_card_total")
    if machine_card_total < 0:
        raise InvalidInput("machine_card_total cannot be negative")
    machine_card_total = money(machine_card_total)
    closed_by = str(getattr(user, "get_username", lambda: user)() or "").strip()
    if not closed_by:
        raise InvalidInput("a logged-in user is required")

    start, end = day_bounds(business_date)

    with transaction.atomic():
        # Lock the store row so two managers cannot close the same day at once.
        try:
            store = Store.objects.select_for_update().get(pk=store_code)
        except Store.DoesNotExist:
            raise StoreNotFound(f"Store {store_code} does not exist")

        if DayClose.objects.filter(store=store, business_date=business_date).exists():
            raise AlreadyClosed(f"Day {business_date} is already closed for {store_code}")

        day_bills = Bill.objects.filter(store=store, bill_datetime__gte=start,
                                        bill_datetime__lt=end)

        # 1. Held bills must be cleared first
        held = day_bills.filter(status=Bill.Status.HELD).count()
        if held:
            raise HeldBillsExist(f"Cannot close day: there are {held} held bill(s)",
                                 held_count=held)

        completed = day_bills.filter(status=Bill.Status.COMPLETED)
        valid_types = {Bill.BillType.SALE, Bill.BillType.REFUND}
        bad = completed.exclude(bill_type__in=valid_types).values_list("bill_no", flat=True)
        if bad:
            raise BadBillData(f"Unknown bill_type on bills: {', '.join(bad)}")

        # 2. Tender totals (refunds reduce the totals)
        tenders = defaultdict(lambda: ZERO)
        rows = BillTender.objects.filter(bill__in=completed).values_list(
            "bill__bill_type", "tender_type", "amount")
        for bill_type, tender_type, amount in rows:
            if tender_type not in KNOWN_TENDERS:
                # FIX: PHP silently dropped unknown tenders -> finance short.
                raise BadBillData(f"Unknown tender type '{tender_type}'")
            tenders[tender_type] += -amount if bill_type == Bill.BillType.REFUND else amount
        cash, card, upi = (tenders["CASH"], tenders["CARD"], tenders["UPI"])

        # 3. Sales and GST (MRP is GST-inclusive; GST worked out per line)
        sales = ZERO
        gst = ZERO
        items = BillItem.objects.filter(bill__in=completed).values_list(
            "bill__bill_type", "qty", "mrp", "discount", "gst_rate")
        for bill_type, qty, mrp, discount, gst_rate in items:
            line = line_amount(qty, mrp, discount)
            tax = line_gst(line, gst_rate)
            if bill_type == Bill.BillType.REFUND:
                line, tax = -line, -tax
            sales += line
            gst += tax

        # 4. Card check against the machine slip (tolerance Rs 1, both directions)
        variance = card - machine_card_total
        if not card_variance_ok(variance):
            raise CardVarianceTooHigh(f"Card variance too high: {variance}",
                                      variance=variance)

        # 5. Loyalty: 1 point per Rs 100, max 500 per bill, sales only
        given = defaultdict(int)
        skipped = defaultdict(int)
        sale_bills = completed.filter(bill_type=Bill.BillType.SALE).exclude(
            customer_mobile="").values_list("customer_mobile", "net_amount")
        for mobile, net_amount in sale_bills:
            mobile = (mobile or "").strip()
            if not mobile:
                continue
            pts = loyalty_points(net_amount)
            if pts == 0:
                continue
            updated = Loyalty.objects.filter(pk=mobile).update(points=F("points") + pts)
            if updated:
                given[mobile] += pts
            else:
                skipped[mobile] += pts   # customer not in loyalty table (see NOTES.md Q1)

        # 6. Mark the day as closed
        now = timezone.now()
        try:
            DayClose.objects.create(
                store=store, business_date=business_date, closed_by=closed_by,
                closed_at=now, cash_total=cash, card_total=card, upi_total=upi,
                machine_card_total=machine_card_total, variance=variance)
        except IntegrityError:
            raise AlreadyClosed(f"Day {business_date} is already closed for {store_code}")

        # 7. Finance rows: one per tender + sales (excl. GST) + GST
        finance = [("CASH", cash), ("CARD", card), ("UPI", upi),
                   ("SALES", sales - gst), ("GST", gst)]
        FinInterface.objects.bulk_create([
            FinInterface(store=store, business_date=business_date, gl_type=gl,
                         amount=amt, created_at=now)
            for gl, amt in finance
        ])

    return DayCloseResult(
        store_code=store_code, business_date=business_date,
        cash_total=cash, card_total=card, upi_total=upi,
        sales_incl_gst=sales, sales_excl_gst=sales - gst, gst_total=gst,
        machine_card_total=machine_card_total, variance=variance,
        loyalty_points_given=dict(given), loyalty_skipped=dict(skipped),
        finance_rows=finance,
    )
