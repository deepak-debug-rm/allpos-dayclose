from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import DayCloseRequestSerializer
from .services import (
    AlreadyClosed, BadBillData, CardVarianceTooHigh, DayCloseError, HeldBillsExist,
    InvalidInput, StoreNotFound, close_day,
)

STATUS_FOR_ERROR = {
    InvalidInput: status.HTTP_400_BAD_REQUEST,
    StoreNotFound: status.HTTP_404_NOT_FOUND,
    AlreadyClosed: status.HTTP_409_CONFLICT,
    HeldBillsExist: 422,
    CardVarianceTooHigh: 422,
    BadBillData: 422,
}


def _money(d):
    return f"{d:.2f}"


class DayCloseView(APIView):
    """POST /api/day-close/  (login required; the user comes from the session, not the body)."""

    def post(self, request):
        ser = DayCloseRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        try:
            r = close_day(data["store_code"], data["business_date"],
                          data["machine_card_total"], request.user)
        except DayCloseError as exc:
            body = {"error": exc.code, "detail": exc.message}
            for k, v in exc.extra.items():
                body[k] = _money(v) if hasattr(v, "quantize") else v
            return Response(body, status=STATUS_FOR_ERROR.get(type(exc), 400))

        return Response({
            "message": "Day closed successfully",
            "store_code": r.store_code,
            "business_date": r.business_date.isoformat(),
            "cash_total": _money(r.cash_total),
            "card_total": _money(r.card_total),
            "upi_total": _money(r.upi_total),
            "sales_incl_gst": _money(r.sales_incl_gst),
            "sales_excl_gst": _money(r.sales_excl_gst),
            "gst_total": _money(r.gst_total),
            "machine_card_total": _money(r.machine_card_total),
            "card_variance": _money(r.variance),
            "loyalty_points_given": r.loyalty_points_given,
            "loyalty_points_total": r.total_loyalty_points,
            "loyalty_skipped_customers": r.loyalty_skipped,
            "finance_rows": [{"gl_type": gl, "amount": _money(a)} for gl, a in r.finance_rows],
        }, status=status.HTTP_200_OK)
