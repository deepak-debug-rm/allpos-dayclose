import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Store",
            fields=[
                ("store_code", models.CharField(max_length=10, primary_key=True, serialize=False)),
                ("store_name", models.CharField(blank=True, default="", max_length=100)),
            ],
            options={"db_table": "stores"},
        ),
        migrations.CreateModel(
            name="Loyalty",
            fields=[
                ("customer_mobile", models.CharField(max_length=15, primary_key=True, serialize=False)),
                ("points", models.IntegerField(default=0)),
            ],
            options={"db_table": "loyalty"},
        ),
        migrations.CreateModel(
            name="Bill",
            fields=[
                ("bill_no", models.CharField(max_length=20, primary_key=True, serialize=False)),
                ("bill_datetime", models.DateTimeField()),
                ("status", models.CharField(choices=[("C", "Completed"), ("H", "Held"), ("V", "Voided")], max_length=1)),
                ("bill_type", models.CharField(choices=[("SALE", "Sale"), ("REFUND", "Refund")], max_length=10)),
                ("customer_mobile", models.CharField(blank=True, default="", max_length=15)),
                ("net_amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("store", models.ForeignKey(db_column="store_code", on_delete=django.db.models.deletion.PROTECT, related_name="bills", to="dayclose.store")),
            ],
            options={"db_table": "bills"},
        ),
        migrations.CreateModel(
            name="BillItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sku", models.CharField(max_length=20)),
                ("qty", models.IntegerField()),
                ("mrp", models.DecimalField(decimal_places=2, max_digits=12)),
                ("discount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("gst_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("bill", models.ForeignKey(db_column="bill_no", on_delete=django.db.models.deletion.CASCADE, related_name="items", to="dayclose.bill")),
            ],
            options={"db_table": "bill_items"},
        ),
        migrations.CreateModel(
            name="BillTender",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tender_type", models.CharField(choices=[("CASH", "Cash"), ("CARD", "Card"), ("UPI", "UPI")], max_length=10)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("bill", models.ForeignKey(db_column="bill_no", on_delete=django.db.models.deletion.CASCADE, related_name="tenders", to="dayclose.bill")),
            ],
            options={"db_table": "bill_tenders"},
        ),
        migrations.CreateModel(
            name="DayClose",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_date", models.DateField()),
                ("closed_by", models.CharField(max_length=50)),
                ("closed_at", models.DateTimeField()),
                ("cash_total", models.DecimalField(decimal_places=2, max_digits=12)),
                ("card_total", models.DecimalField(decimal_places=2, max_digits=12)),
                ("upi_total", models.DecimalField(decimal_places=2, max_digits=12)),
                ("machine_card_total", models.DecimalField(decimal_places=2, max_digits=12)),
                ("variance", models.DecimalField(decimal_places=2, max_digits=12)),
                ("store", models.ForeignKey(db_column="store_code", on_delete=django.db.models.deletion.PROTECT, related_name="day_closes", to="dayclose.store")),
            ],
            options={"db_table": "day_close"},
        ),
        migrations.CreateModel(
            name="FinInterface",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_date", models.DateField()),
                ("gl_type", models.CharField(choices=[("CASH", "Cash"), ("CARD", "Card"), ("UPI", "Upi"), ("SALES", "Sales"), ("GST", "Gst")], max_length=10)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("created_at", models.DateTimeField()),
                ("store", models.ForeignKey(db_column="store_code", on_delete=django.db.models.deletion.PROTECT, related_name="fin_rows", to="dayclose.store")),
            ],
            options={"db_table": "fin_interface"},
        ),
        migrations.AddIndex(
            model_name="bill",
            index=models.Index(fields=["store", "bill_datetime"], name="bills_store_dt_idx"),
        ),
        migrations.AddConstraint(
            model_name="dayclose",
            constraint=models.UniqueConstraint(fields=("store", "business_date"), name="uniq_day_close_store_date"),
        ),
    ]
