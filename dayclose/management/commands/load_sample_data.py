"""Load the sample CSVs (store S01, around 10 Nov 2026).

    python manage.py load_sample_data            # wipes the tables, loads CSVs
    python manage.py load_sample_data --close    # ...and closes S01 / 2026-11-10 / 44797.00
"""
import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from dayclose.models import (
    Bill, BillItem, BillTender, DayClose, FinInterface, Loyalty, Store,
)
from dayclose.services import DayCloseError, close_day


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load_sample_data(folder):
    """Replace all data with the CSV contents. Returns row counts."""
    folder = Path(folder)
    with transaction.atomic():
        for model in (FinInterface, DayClose, BillTender, BillItem, Bill, Loyalty, Store):
            model.objects.all().delete()

        Store.objects.bulk_create(
            Store(store_code=r["store_code"].strip(), store_name=r["store_name"].strip())
            for r in read_csv(folder / "stores.csv"))
        Bill.objects.bulk_create(
            Bill(bill_no=r["bill_no"].strip(), store_id=r["store_code"].strip(),
                 bill_datetime=datetime.strptime(r["bill_datetime"].strip(), "%Y-%m-%d %H:%M:%S"),
                 status=r["status"].strip(), bill_type=r["bill_type"].strip(),
                 customer_mobile=(r["customer_mobile"] or "").strip(),
                 net_amount=Decimal(r["net_amount"]))
            for r in read_csv(folder / "bills.csv"))
        BillItem.objects.bulk_create(
            BillItem(bill_id=r["bill_no"].strip(), sku=r["sku"].strip(), qty=int(r["qty"]),
                     mrp=Decimal(r["mrp"]), discount=Decimal(r["discount"]),
                     gst_rate=Decimal(r["gst_rate"]))
            for r in read_csv(folder / "bill_items.csv"))
        BillTender.objects.bulk_create(
            BillTender(bill_id=r["bill_no"].strip(), tender_type=r["tender_type"].strip(),
                       amount=Decimal(r["amount"]))
            for r in read_csv(folder / "bill_tenders.csv"))
        Loyalty.objects.bulk_create(
            Loyalty(customer_mobile=r["customer_mobile"].strip(), points=int(r["points"]))
            for r in read_csv(folder / "loyalty.csv"))
    return {m.__name__: m.objects.count()
            for m in (Store, Bill, BillItem, BillTender, Loyalty)}


class Command(BaseCommand):
    help = "Load the sample CSV data; optionally run the S01 day close."

    def add_arguments(self, parser):
        parser.add_argument("--path", default=str(Path(settings.BASE_DIR) / "sample_data"))
        parser.add_argument("--close", action="store_true",
                            help="Close S01 for 2026-11-10 with machine card total 44797.00")

    def handle(self, *args, **opts):
        counts = load_sample_data(opts["path"])
        self.stdout.write(self.style.SUCCESS(f"Loaded: {counts}"))
        if not opts["close"]:
            return

        User = get_user_model()
        user, _ = User.objects.get_or_create(username="manager")
        try:
            r = close_day("S01", date(2026, 11, 10), Decimal("44797.00"), user)
        except DayCloseError as exc:
            raise CommandError(f"{exc.code}: {exc.message}")

        w = self.stdout.write
        w("Day closed: S01 / 2026-11-10")
        w(f"  CASH {r.cash_total}   CARD {r.card_total}   UPI {r.upi_total}")
        w(f"  Sales incl GST {r.sales_incl_gst}   Sales excl GST {r.sales_excl_gst}   GST {r.gst_total}")
        w(f"  Card variance {r.variance}")
        w(f"  Loyalty given: {r.loyalty_points_given} (total {r.total_loyalty_points})")
        w(f"  Loyalty skipped (customer not in loyalty table): {r.loyalty_skipped}")
        w("  Finance rows:")
        for gl, amt in r.finance_rows:
            w(f"    {gl:<6} {amt}")
