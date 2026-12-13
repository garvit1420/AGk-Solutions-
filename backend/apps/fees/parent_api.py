"""What a parent sees and does: their children's fees, and paying them.

Every query here starts from the parent's own :class:`GuardianLink` rows, so a
parent can only ever reach the students the school linked them to.
"""

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import IsPortalStudent
from apps.core.tenancy import school_of
from apps.reports.models import AnnualResult, TermResult
from apps.schools.models import AcademicYear, Enrolment, GuardianLink

from . import services
from .gateway import GatewayError, get_gateway
from .models import ExamEligibility, FeeDemand, Payment, PaymentReceipt

ZERO = Decimal("0")
PENNY = Decimal("0.01")


def _money(value):
    """Two decimal places, always, so every amount in a response looks alike."""
    return str(Decimal(value).quantize(PENNY))
RECEIPTS_PER_CHILD = 10


def _demand_status(amount_due, paid, due_date):
    if amount_due - paid <= ZERO:
        return "paid"
    overdue = due_date < timezone.localdate()
    if paid > ZERO:
        return "overdue" if overdue else "partial"
    return "overdue" if overdue else "unpaid"


def _result_rows(school, enrolment_ids):
    """Published and withheld results per enrolment, as a parent should see them.

    Drafts are left out entirely. A withheld result is listed so the parent knows
    it exists and why it is held, but carries no marks.
    """
    visible = [TermResult.Status.PUBLISHED, TermResult.Status.WITHHELD]
    rows = defaultdict(list)
    for r in (
        TermResult.objects.filter(school=school, enrolment_id__in=enrolment_ids, status__in=visible)
        .select_related("term")
        .order_by("term__exam_scheme_id", "term__sequence")
    ):
        held = r.status == TermResult.Status.WITHHELD
        rows[r.enrolment_id].append(
            {
                "kind": "term",
                "id": r.pk,
                "title": r.term.name,
                "held": held,
                "note": r.withheld_reason if held else "",
                "percent": None if held else str(r.percent),
                "grade": None if held else r.grade,
                "outcome": None if held else r.outcome,
                "outcome_label": None if held else r.get_outcome_display(),
                "published_at": r.published_at,
            }
        )
    for r in AnnualResult.objects.filter(
        school=school, enrolment_id__in=enrolment_ids, status__in=visible
    ):
        held = r.status == AnnualResult.Status.WITHHELD
        rows[r.enrolment_id].append(
            {
                "kind": "annual",
                "id": r.pk,
                "title": "Annual result",
                "held": held,
                "note": r.withheld_reason if held else r.promotion_note,
                "percent": None if held else str(r.percent),
                "grade": None if held else r.grade,
                "outcome": None if held else r.promotion,
                "outcome_label": None if held else r.get_promotion_display(),
                "published_at": r.published_at,
            }
        )
    return rows


class ChildrenView(APIView):
    """The parent's children with dues, per-fee breakdown, exam status and receipts."""

    permission_classes = [IsPortalStudent]

    def get(self, request):
        school = school_of(request)
        year = AcademicYear.objects.filter(school=school, is_current=True).first()
        students = [
            link.student
            for link in GuardianLink.objects.filter(school=school, user=request.user)
            .select_related("student")
            .order_by("student__first_name", "student__id")
            if link.student.is_active
        ]

        enrolments = {}
        if year and students:
            enrolments = {
                e.student_id: e
                for e in Enrolment.objects.filter(
                    school=school,
                    academic_year=year,
                    student__in=students,
                    status=Enrolment.Status.ACTIVE,
                ).select_related("section__class_level")
            }
        enrolment_ids = [e.id for e in enrolments.values()]

        demands = defaultdict(list)
        for d in (
            FeeDemand.objects.filter(school=school, enrolment_id__in=enrolment_ids)
            .annotate(paid_sum=Sum("payments__amount"))
            .order_by("due_date", "id")
        ):
            paid = d.paid_sum or ZERO
            demands[d.enrolment_id].append(
                {
                    "id": d.pk,
                    "label": d.label,
                    "due_date": d.due_date,
                    "amount_due": _money(d.amount_due),
                    "paid": _money(min(paid, d.amount_due)),
                    "outstanding": _money(max(d.amount_due - paid, ZERO)),
                    "status": _demand_status(d.amount_due, paid, d.due_date),
                }
            )

        eligibility = defaultdict(list)
        for e in ExamEligibility.objects.filter(
            school=school, enrolment_id__in=enrolment_ids
        ).select_related("term"):
            eligibility[e.enrolment_id].append(
                {
                    "term": e.term.name,
                    "decision": e.decision,
                    "label": e.get_decision_display(),
                    "may_sit_exam": e.may_sit_exam,
                    "overridden": e.is_overridden,
                }
            )

        receipts = defaultdict(list)
        for r in PaymentReceipt.objects.filter(
            school=school, enrolment_id__in=enrolment_ids
        ).select_related("enrolment__student", "enrolment__section__class_level", "paid_by"):
            if len(receipts[r.enrolment_id]) < RECEIPTS_PER_CHILD:
                receipts[r.enrolment_id].append(services.receipt_row(r))

        results = _result_rows(school, enrolment_ids)

        children = []
        for student in students:
            enrolment = enrolments.get(student.id)
            rows = demands.get(enrolment.id, []) if enrolment else []
            due = sum((Decimal(r["amount_due"]) for r in rows), ZERO)
            paid = sum((Decimal(r["paid"]) for r in rows), ZERO)
            children.append(
                {
                    "student_id": student.id,
                    "name": student.full_name,
                    "admission_number": student.admission_number,
                    "enrolment_id": enrolment.id if enrolment else None,
                    "section": str(enrolment.section) if enrolment else None,
                    "roll_number": enrolment.roll_number if enrolment else None,
                    "due": _money(due),
                    "paid": _money(paid),
                    "outstanding": _money(max(due - paid, ZERO)),
                    "demands": rows,
                    "eligibility": eligibility.get(enrolment.id, []) if enrolment else [],
                    "receipts": receipts.get(enrolment.id, []) if enrolment else [],
                    "results": results.get(enrolment.id, []) if enrolment else [],
                }
            )
        return Response(
            {
                "school": school.name,
                "academic_year": year.name if year else None,
                "gateway": {"name": get_gateway().name, "simulated": get_gateway().is_simulated},
                "children": children,
            }
        )


class PaySerializer(serializers.Serializer):
    enrolment = serializers.IntegerField()
    amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False
    )


class PayView(APIView):
    """Pays some or all of a child's outstanding fees through the gateway."""

    permission_classes = [IsPortalStudent]
    throttle_scope = "payments"

    def post(self, request):
        school = school_of(request)
        serializer = PaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # 404 for any enrolment that is not one of this parent's own children, so
        # the response cannot be used to discover other families' students.
        enrolment = get_object_or_404(
            Enrolment.objects.select_related("student", "section__class_level"),
            pk=data["enrolment"],
            school=school,
            academic_year__is_current=True,
            status=Enrolment.Status.ACTIVE,
            student__guardian_links__user=request.user,
        )

        with transaction.atomic():
            outstanding = services.total_outstanding(school, enrolment)
            if outstanding <= ZERO:
                return Response({"detail": "There is nothing outstanding for this student."}, status=400)
            amount = data.get("amount", outstanding)
            if amount > outstanding:
                return Response(
                    {"detail": f"That is more than the Rs. {outstanding} outstanding."}, status=400
                )

            gateway = get_gateway()
            if gateway.needs_checkout:
                # Real provider: only an order is created here. Nothing is
                # recorded until VerifyPaymentView sees a validly signed payment.
                try:
                    checkout = gateway.create_order(
                        amount=amount,
                        receipt=f"enr{enrolment.pk}",
                        notes={"enrolment": str(enrolment.pk), "user": str(request.user.pk)},
                    )
                except GatewayError as exc:
                    return Response({"detail": str(exc)}, status=502)
                return Response({"checkout": checkout})
            charge = gateway.charge(
                amount=amount,
                payer=request.user,
                description=f"{school.name} fees for {enrolment.student.full_name}",
            )
            if not charge.success:
                return Response(
                    {"detail": charge.message or "The payment was declined. Nothing was charged."},
                    status=402,
                )

            receipt, _ = services.apply_payment(
                school,
                enrolment,
                amount,
                mode=Payment.Mode.ONLINE,
                reference=charge.reference,
                user=request.user,
                is_demo=gateway.is_simulated,
            )
            services.refresh_eligibility(school, enrolment)

        receipt = PaymentReceipt.objects.select_related(
            "enrolment__student", "enrolment__section__class_level", "paid_by"
        ).get(pk=receipt.pk)
        return Response(services.receipt_row(receipt), status=201)


class VerifySerializer(serializers.Serializer):
    order_id = serializers.CharField(max_length=60)
    payment_id = serializers.CharField(max_length=60)
    signature = serializers.CharField(max_length=200)


class VerifyPaymentView(APIView):
    """Records a payment the browser says Razorpay completed.

    The browser is not trusted. The signature proves Razorpay issued this
    payment id for this order; the amount and the student come from Razorpay's
    own copy of the order, which this server created, never from the request.
    """

    permission_classes = [IsPortalStudent]
    throttle_scope = "payments"

    def post(self, request):
        school = school_of(request)
        serializer = VerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        gateway = get_gateway()
        if not gateway.needs_checkout:
            return Response({"detail": "Online checkout is not enabled."}, status=400)

        try:
            order = gateway.verify(
                order_id=data["order_id"], payment_id=data["payment_id"], signature=data["signature"]
            )
        except GatewayError as exc:
            return Response({"detail": str(exc)}, status=502)
        if order is None:
            return Response({"detail": "The payment could not be verified. Nothing was recorded."}, status=400)

        notes = order.get("notes") or {}
        paid_paise = int(order.get("amount_paid") or 0)
        if order.get("status") != "paid" or paid_paise <= 0 or notes.get("user") != str(request.user.pk):
            return Response({"detail": "This payment has not been completed."}, status=400)

        enrolment = get_object_or_404(
            Enrolment.objects.select_related("student", "section__class_level"),
            pk=notes.get("enrolment"),
            school=school,
            student__guardian_links__user=request.user,
        )
        amount = (Decimal(paid_paise) / 100).quantize(PENNY)

        with transaction.atomic():
            # The same payment id arriving twice (double click, retry) must not
            # be recorded twice.
            existing = PaymentReceipt.objects.filter(school=school, reference=data["payment_id"]).first()
            if existing is None:
                existing, _ = services.apply_payment(
                    school,
                    enrolment,
                    amount,
                    mode=Payment.Mode.ONLINE,
                    reference=data["payment_id"],
                    user=request.user,
                    is_demo=False,
                )
                services.refresh_eligibility(school, enrolment)
        if existing is None:
            return Response({"detail": "Nothing was outstanding, so no receipt was issued."}, status=409)

        receipt = PaymentReceipt.objects.select_related(
            "enrolment__student", "enrolment__section__class_level", "paid_by"
        ).get(pk=existing.pk)
        return Response(services.receipt_row(receipt), status=201)
