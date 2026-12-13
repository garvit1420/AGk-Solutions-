"""A student's own fees.

Answers to the two questions of plan section 2.1: ``IsPortalStudent`` does accept the
student role (the older parent paths stay as they were), and college students
have ``Enrolment`` rows, so fee demands stay tied to the enrolment and only
needed seeding. Nothing here takes a student id from the client.
"""

import json
import logging
import uuid

from django.conf import settings
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent
from apps.core.settings_registry import get_setting
from apps.core.tenancy import school_of
from apps.schools.models import Enrolment

from . import receipt_pdf, services, student_payments
from .gateway import GatewayError, get_gateway
from .models import FeeDemand, GatewayOrder, PaymentReceipt

log = logging.getLogger(__name__)


def current_enrolment(student):
    return (
        Enrolment.objects.filter(
            school=student.school_id,
            student=student,
            academic_year__is_current=True,
            status=Enrolment.Status.ACTIVE,
        )
        .select_related("section__class_level", "school", "student")
        .first()
    )


def _demands(enrolment):
    if enrolment is None:
        return []
    return list(
        FeeDemand.objects.filter(school=enrolment.school_id, enrolment=enrolment)
        .annotate(paid_sum=Sum("payments__amount"))
        .order_by("due_date", "id")
    )


def _owed(demand):
    return max(demand.amount_due - (demand.paid_sum or 0), 0)


def _receipts(student):
    return PaymentReceipt.objects.filter(
        school=student.school_id, enrolment__student=student
    ).select_related("enrolment__student", "enrolment__section__class_level", "paid_by", "school")


def _gateway_info():
    gateway = get_gateway()
    key_id = getattr(gateway, "key_id", "")
    return {
        "name": gateway.name,
        "simulated": gateway.is_simulated,
        "key_id": key_id,
        "is_test": key_id.startswith("rzp_test_"),
    }


class MyFeesView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        rows = _demands(current_enrolment(request.student))
        return Response(
            {
                "outstanding_paise": int(sum(_owed(d) for d in rows) * 100),
                "allow_partial": get_setting(school_of(request), "fees.allow_partial"),
                "demands": [
                    {
                        "id": d.pk,
                        "label": d.label,
                        "due_date": d.due_date,
                        "amount": str(d.amount_due),
                        "outstanding": f"{_owed(d):.2f}",
                        "status": d.status,
                    }
                    for d in rows
                ],
                "receipts": [services.receipt_row(r) for r in _receipts(request.student)],
                "gateway": _gateway_info(),
            }
        )


class PaySerializer(serializers.Serializer):
    demand_ids = serializers.ListField(child=serializers.IntegerField(), required=False, max_length=100)
    amount = serializers.IntegerField(min_value=1, required=False, help_text="In paise.")


def _receipt_response(order):
    receipt = _receipts(order.student).filter(pk=order.receipt_id).first()
    if receipt is None:
        return Response(
            {"detail": "Payment received, but nothing was outstanding. The office will refund it."},
            status=409,
        )
    return Response({"receipt": services.receipt_row(receipt)}, status=201)


class MyFeePayView(APIView):
    permission_classes = [IsStudent]
    student_may_write = True
    throttle_scope = "payments"

    def post(self, request):
        serializer = PaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        chosen = set(serializer.validated_data.get("demand_ids") or [])
        school = school_of(request)

        enrolment = current_enrolment(request.student)
        rows = _demands(enrolment)
        if chosen - {d.pk for d in rows}:
            return Response({"detail": "Fee not found."}, status=404)
        selected = [d for d in rows if not chosen or d.pk in chosen]
        outstanding = int(sum(_owed(d) for d in selected) * 100)
        if outstanding <= 0:
            return Response({"detail": "There is nothing outstanding."}, status=400)
        amount = serializer.validated_data.get("amount", outstanding)
        if amount > outstanding:
            return Response({"detail": "That is more than the amount outstanding."}, status=400)
        if amount < outstanding and not get_setting(school, "fees.allow_partial"):
            return Response({"detail": "Part payment is not allowed. Pay the full amount."}, status=400)

        gateway = get_gateway()
        if gateway.needs_checkout:
            try:
                checkout = gateway.create_order(
                    amount=student_payments.rupees(amount),
                    receipt=f"enr{enrolment.pk}",
                    notes={"student": str(request.student.pk)},
                )
            except GatewayError as exc:
                return Response({"detail": str(exc)}, status=502)
            order_id = checkout["order_id"]
        else:
            order_id = f"sim_order_{uuid.uuid4().hex[:16]}"

        order = GatewayOrder.objects.create(
            school=school,
            student=request.student,
            enrolment=enrolment,
            order_id=order_id,
            amount_paise=amount,
            demand_ids=sorted(chosen),
        )
        student_payments.audit_order(order, request.user)
        if gateway.needs_checkout:
            return Response({"checkout": checkout})

        charge = gateway.charge(
            amount=student_payments.rupees(amount), payer=request.user, description=f"{school.name} fees"
        )
        if not charge.success:
            return Response({"detail": charge.message or "The payment was declined."}, status=402)
        order = student_payments.record_order_payment(
            order.pk, charge.reference, amount, is_demo=True, user=request.user
        )
        return _receipt_response(order)


class VerifySerializer(serializers.Serializer):
    order_id = serializers.CharField(max_length=60)
    payment_id = serializers.CharField(max_length=60)
    signature = serializers.CharField(max_length=200)


class MyFeeVerifyView(APIView):
    """The browser says Razorpay took the money. Nothing it says is trusted."""

    permission_classes = [IsStudent]
    student_may_write = True
    throttle_scope = "payments"

    def post(self, request):
        serializer = VerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = get_object_or_404(
            GatewayOrder, order_id=data["order_id"], student=request.student, school=school_of(request)
        )
        gateway = get_gateway()
        if not gateway.needs_checkout:
            return Response({"detail": "Online checkout is not enabled."}, status=400)
        try:
            remote = gateway.verify(
                order_id=order.order_id, payment_id=data["payment_id"], signature=data["signature"]
            )
        except GatewayError as exc:
            return Response({"detail": str(exc)}, status=502)
        if remote is None:
            return Response({"detail": "The payment could not be verified."}, status=400)
        paid = int(remote.get("amount_paid") or 0)
        if remote.get("status") != "paid" or paid <= 0:
            return Response({"detail": "This payment has not been completed."}, status=400)

        order = student_payments.record_order_payment(order.pk, data["payment_id"], paid, user=request.user)
        if order.purpose != GatewayOrder.Purpose.FEES:
            return Response({"paid": True}, status=201)
        return _receipt_response(order)


class RazorpayWebhookView(APIView):
    """Razorpay calls this, so a closed tab cannot lose a payment."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        body = request.body
        signature = request.headers.get("X-Razorpay-Signature", "")
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        if not student_payments.valid_webhook_signature(body, signature, secret):
            return Response({"detail": "Bad signature."}, status=400)
        try:
            event = json.loads(body)
            name = event["event"]
            payload = event["payload"]
            if name not in ("payment.captured", "order.paid", "payment.failed"):
                return Response({"ignored": True})
            payment = payload["payment"]["entity"]
            order_id = payment["order_id"]
            payment_id = payment["id"]
            paise = int(payload["order"]["entity"]["amount_paid"] if name == "order.paid" else payment["amount"])
        except (ValueError, KeyError, TypeError):
            return Response({"ignored": True})

        order = GatewayOrder.objects.filter(order_id=order_id).first()
        if order is None:
            return Response({"ignored": True})  # e.g. an order made by the parent portal
        if name == "payment.failed":
            if order.status == GatewayOrder.Status.CREATED:
                order.status = GatewayOrder.Status.FAILED
                order.save(update_fields=["status", "updated_at"])
                student_payments.audit_order(order)
        elif paise > 0:
            student_payments.record_order_payment(order.pk, payment_id, paise)
        return Response({"ok": True})


class MyReceiptPdfView(APIView):
    permission_classes = [IsStudent]

    def get(self, request, pk):
        receipt = get_object_or_404(_receipts(request.student), pk=pk)
        response = HttpResponse(receipt_pdf.render(receipt), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="receipt-{receipt.pk}.pdf"'
        response["Cache-Control"] = "no-store"
        return response
