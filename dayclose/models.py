"""Django models for the tables in schema.sql."""
from django.db import models


class Store(models.Model):
    store_code = models.CharField(max_length=10, primary_key=True)
    store_name = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        db_table = "stores"

    def __str__(self):
        return self.store_code


class Bill(models.Model):
    class Status(models.TextChoices):
        COMPLETED = "C", "Completed"
        HELD = "H", "Held"
        VOIDED = "V", "Voided"

    class BillType(models.TextChoices):
        SALE = "SALE", "Sale"
        REFUND = "REFUND", "Refund"   # refund amounts are stored as positive numbers

    bill_no = models.CharField(max_length=20, primary_key=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, db_column="store_code",
                              related_name="bills")
    bill_datetime = models.DateTimeField()
    status = models.CharField(max_length=1, choices=Status.choices)
    bill_type = models.CharField(max_length=10, choices=BillType.choices)
    customer_mobile = models.CharField(max_length=15, blank=True, default="")
    net_amount = models.DecimalField(max_digits=12, decimal_places=2)   # GST-inclusive

    class Meta:
        db_table = "bills"
        indexes = [models.Index(fields=["store", "bill_datetime"], name="bills_store_dt_idx")]

    def __str__(self):
        return self.bill_no


class BillItem(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, db_column="bill_no",
                             related_name="items")
    sku = models.CharField(max_length=20)
    qty = models.IntegerField()
    mrp = models.DecimalField(max_digits=12, decimal_places=2)        # per unit, GST-inclusive
    discount = models.DecimalField(max_digits=12, decimal_places=2)   # rupee discount for whole line
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2)    # percent, e.g. 5.00

    class Meta:
        db_table = "bill_items"


class BillTender(models.Model):
    class TenderType(models.TextChoices):
        CASH = "CASH", "Cash"
        CARD = "CARD", "Card"
        UPI = "UPI", "UPI"

    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, db_column="bill_no",
                             related_name="tenders")
    tender_type = models.CharField(max_length=10, choices=TenderType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = "bill_tenders"


class Loyalty(models.Model):
    customer_mobile = models.CharField(max_length=15, primary_key=True)
    points = models.IntegerField(default=0)

    class Meta:
        db_table = "loyalty"


class DayClose(models.Model):
    store = models.ForeignKey(Store, on_delete=models.PROTECT, db_column="store_code",
                              related_name="day_closes")
    business_date = models.DateField()
    closed_by = models.CharField(max_length=50)
    closed_at = models.DateTimeField()
    cash_total = models.DecimalField(max_digits=12, decimal_places=2)
    card_total = models.DecimalField(max_digits=12, decimal_places=2)
    upi_total = models.DecimalField(max_digits=12, decimal_places=2)
    machine_card_total = models.DecimalField(max_digits=12, decimal_places=2)
    variance = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = "day_close"
        constraints = [
            # FIX: the PHP had no such rule, so a day could be closed twice.
            models.UniqueConstraint(fields=["store", "business_date"],
                                    name="uniq_day_close_store_date"),
        ]


class FinInterface(models.Model):
    class GlType(models.TextChoices):
        CASH = "CASH"
        CARD = "CARD"
        UPI = "UPI"
        SALES = "SALES"
        GST = "GST"

    store = models.ForeignKey(Store, on_delete=models.PROTECT, db_column="store_code",
                              related_name="fin_rows")
    business_date = models.DateField()
    gl_type = models.CharField(max_length=10, choices=GlType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField()

    class Meta:
        db_table = "fin_interface"
