"""Pure business-rule helpers (no Django imports) so they are easy to test."""
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")
CARD_TOLERANCE = Decimal("1.00")      # Rs 1 allowed difference vs card machine slip
LOYALTY_RUPEES_PER_POINT = Decimal("100")
LOYALTY_MAX_POINTS_PER_BILL = 500


def money(value) -> Decimal:
    """Round to 2 places the way PHP round() does (half away from zero)."""
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def day_bounds(business_date: date):
    """[start, end) datetimes covering the whole business date."""
    start = datetime.combine(business_date, time.min)
    return start, start + timedelta(days=1)


def line_amount(qty, mrp, discount) -> Decimal:
    """GST-inclusive value of one bill line after the line discount."""
    return Decimal(qty) * Decimal(mrp) - Decimal(discount)


def line_gst(line: Decimal, gst_rate) -> Decimal:
    """GST contained in a GST-inclusive line value, rounded to 2 places."""
    rate = Decimal(gst_rate)
    return money(line - (line / (1 + rate / 100)))


def loyalty_points(net_amount) -> int:
    """1 point per Rs 100 of bill value, max 500 per bill, never negative."""
    pts = int((Decimal(net_amount) / LOYALTY_RUPEES_PER_POINT).to_integral_value(rounding="ROUND_FLOOR"))
    return max(0, min(pts, LOYALTY_MAX_POINTS_PER_BILL))


def card_variance_ok(variance: Decimal) -> bool:
    """Both directions: POS higher OR lower than the slip beyond Rs 1 is rejected."""
    return abs(variance) <= CARD_TOLERANCE
