from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.api.permissions import CanManageFees, CanOverride
from apps.core.tenancy import school_of
from apps.ingestion.models import DataKind, UploadBatch
from apps.ingestion.sheets import SheetError, find_column, read_rows
from apps.ingestion.validators import validate_spreadsheet
from apps.schools.models import Enrolment

from . import services
from .models import ExamEligibility, FeeDemand, Payment, PaymentReceipt


class FeeStatusView(APIView):
    """Every student's dues, payments and eligibility for the term."""

    permission_classes = [CanManageFees]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        enrolments = services.scheme_enrolments(school, term).order_by(
            "section__class_level__number", "section__name", "roll_number"
        )
        section = request.query_params.get("section")
        if section:
            enrolments = enrolments.filter(section_id=section)
        # One semester, one branch (the section's name), or both.
        semester = request.query_params.get("semester", "")
        if semester.isdigit():
            enrolments = enrolments.filter(section__class_level__number=int(semester))
        branch = request.query_params.get("branch")
        if branch:
            enrolments = enrolments.filter(section__name=branch)
        enrolments = list(enrolments)
        ids = [e.id for e in enrolments]

        due = dict(
            FeeDemand.objects.filter(school=school, enrolment_id__in=ids)
            .values("enrolment_id")
            .annotate(total=Sum("amount_due"))
            .values_list("enrolment_id", "total")
        )
        paid = dict(
            Payment.objects.filter(school=school, fee_demand__enrolment_id__in=ids)
            .values("fee_demand__enrolment_id")
            .annotate(total=Sum("amount"))
            .values_list("fee_demand__enrolment_id", "total")
        )
        decisions = {
            d.enrolment_id: d
            for d in ExamEligibility.objects.filter(
                school=school, term=term, enrolment_id__in=ids
            ).select_related("overridden_by")
        }

        status_filter = request.query_params.get("decision")
        payment = request.query_params.get("payment")
        rows = []
        totals = {"due": Decimal("0"), "paid": Decimal("0"), "students_with_dues": 0}
        counts = {"eligible": 0, "blocked": 0, "result_withheld": 0, "overridden": 0, "not_computed": 0}
        for e in enrolments:
            total_due = due.get(e.id) or Decimal("0")
            total_paid = paid.get(e.id) or Decimal("0")
            outstanding = max(total_due - total_paid, Decimal("0"))
            d = decisions.get(e.id)
            decision = d.decision if d else None
            if d is None:
                counts["not_computed"] += 1
            elif d.is_overridden:
                counts["overridden"] += 1
            else:
                counts[decision] += 1
            totals["due"] += total_due
            totals["paid"] += min(total_paid, total_due)
            totals["students_with_dues"] += outstanding > 0

            # A student with nothing billed counts as neither.
            if payment == "pending" and not outstanding:
                continue
            if payment == "paid" and (outstanding or not total_due):
                continue

            if status_filter == "overridden":
                if not (d and d.is_overridden):
                    continue
            elif status_filter and (decision != status_filter or (d and d.is_overridden)):
                continue
            rows.append(
                {
                    "enrolment_id": e.id,
                    "student": e.student.full_name,
                    "admission_number": e.student.admission_number,
                    "section": str(e.section),
                    "roll_number": e.roll_number,
                    "guardian_email": e.student.guardian_email,
                    "due": str(total_due),
                    "paid": str(total_paid),
                    "outstanding": str(outstanding),
                    "eligibility_id": d.pk if d else None,
                    "decision": decision,
                    "decision_label": d.get_decision_display() if d else "Not computed",
                    "overridden": bool(d and d.is_overridden),
                    "override_reason": d.override_reason if d else "",
                    "overridden_by": (
                        d.overridden_by.get_full_name() if d and d.overridden_by else None
                    ),
                }
            )
        return Response(
            {
                "term": term.pk,
                "totals": {k: str(v) if isinstance(v, Decimal) else v for k, v in totals.items()},
                "counts": counts,
                "results": rows,
            }
        )


class ComputeEligibilityView(APIView):
    permission_classes = [CanManageFees]

    def post(self, request):
        term = resolve_term(request)
        count = services.compute_eligibility(school_of(request), term)
        return Response({"computed": count})


class DemoPaymentSerializer(serializers.Serializer):
    enrolment = serializers.IntegerField()


class DemoPaymentView(APIView):
    """Simulates a parent paying all dues online. Recorded as a demo payment."""

    permission_classes = [CanManageFees]

    def post(self, request):
        school = school_of(request)
        serializer = DemoPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        enrolment = get_object_or_404(
            Enrolment.objects.select_related("student", "section__class_level"),
            pk=serializer.validated_data["enrolment"],
            school=school,
        )
        amount = services.total_outstanding(school, enrolment)
        if amount <= 0:
            return Response({"detail": "Nothing is outstanding for this student."}, status=400)
        with transaction.atomic():
            services.record_payment(
                school,
                enrolment,
                amount,
                mode=Payment.Mode.DEMO,
                reference="DEMO",
                user=request.user,
                is_demo=True,
            )
            term = resolve_term(request)
            services.compute_eligibility(school, term, enrolments=[enrolment])
        return Response({"paid": str(amount)})


class OverrideSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=10, max_length=1000, trim_whitespace=True)


class OverrideEligibilityView(APIView):
    permission_classes = [CanOverride]

    def post(self, request, pk):
        decision = get_object_or_404(
            ExamEligibility.objects.select_related("enrolment__student"),
            pk=pk,
            school=school_of(request),
        )
        if decision.decision == ExamEligibility.Decision.ELIGIBLE:
            return Response({"detail": "This student is already eligible."}, status=400)
        if decision.is_overridden:
            return Response({"detail": "Already overridden."}, status=409)
        serializer = OverrideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.override_eligibility(decision, request.user, serializer.validated_data["reason"])
        return Response({"overridden": True})


class FeeReminderView(APIView):
    permission_classes = [CanManageFees]

    def post(self, request):
        term = resolve_term(request)
        sent, skipped = services.send_fee_reminders(school_of(request), term)
        return Response({"sent": sent, "skipped_no_email": skipped})


class FeeUploadView(APIView):
    """Applies payments from a sheet: Admission No, Amount, Reference, Mode."""

    permission_classes = [CanManageFees]
    throttle_scope = "uploads"

    def post(self, request):
        school = school_of(request)
        term = resolve_term(request)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response({"detail": "Attach the fee sheet as 'file'."}, status=400)
        try:
            validate_spreadsheet(uploaded)
            headers, raw_rows = read_rows(uploaded)
        except SheetError as exc:
            return Response({"detail": str(exc)}, status=400)
        except Exception as exc:
            return Response({"detail": " ".join(getattr(exc, "messages", [str(exc)]))}, status=400)

        admission_col = find_column(headers, "admission")
        amount_col = find_column(headers, "amount")
        reference_col = find_column(headers, "reference", "receipt", "utr")
        mode_col = find_column(headers, "mode")
        if not admission_col or not amount_col:
            return Response(
                {"detail": "The sheet needs 'Admission No' and 'Amount' columns."}, status=400
            )

        year = term.exam_scheme.academic_year
        enrolments = {
            e.student.admission_number: e
            for e in Enrolment.objects.filter(
                school=school, academic_year=year, status=Enrolment.Status.ACTIVE
            ).select_related("student", "section__class_level")
        }
        modes = {m.value for m in Payment.Mode if m not in (Payment.Mode.DEMO, Payment.Mode.ONLINE)}
        errors, parsed = [], []
        for row_number, values in raw_rows:
            admission = str(values.get(admission_col) or "").strip()
            enrolment = enrolments.get(admission)
            if enrolment is None:
                errors.append({"row": row_number, "column": "Admission No", "message": f"'{admission}' not found."})
                continue
            try:
                amount = Decimal(str(values.get(amount_col)).strip())
                if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                errors.append({"row": row_number, "column": "Amount", "message": "Must be a positive amount."})
                continue
            mode = str(values.get(mode_col) or "cash").strip().lower().replace(" ", "_") if mode_col else "cash"
            if mode not in modes:
                errors.append({"row": row_number, "column": "Mode", "message": f"Use one of: {', '.join(sorted(modes))}."})
                continue
            reference = str(values.get(reference_col) or "").strip()[:60] if reference_col else ""
            parsed.append((enrolment, amount, mode, reference))

        with transaction.atomic():
            uploaded.seek(0)
            batch = UploadBatch.objects.create(
                school=school,
                data_kind=DataKind.FEES,
                original_filename=uploaded.name[:255],
                stored_file=uploaded,
                academic_year=year,
                uploaded_by=request.user,
                rows_total=len(raw_rows),
                rows_rejected=len(errors),
                error_report=errors,
                status=UploadBatch.Status.FAILED if errors else UploadBatch.Status.COMPLETED,
            )
            if errors:
                return Response({"batch": batch.pk, "errors": errors}, status=400)
            unapplied = Decimal("0")
            for enrolment, amount, mode, reference in parsed:
                unapplied += services.record_payment(
                    school, enrolment, amount, mode=mode, reference=reference, user=request.user
                )
            batch.rows_imported = len(parsed)
            batch.save(update_fields=["rows_imported", "updated_at"])
            services.compute_eligibility(school, term, enrolments=[p[0] for p in parsed])
        return Response(
            {"batch": batch.pk, "rows_imported": len(parsed), "unapplied_amount": str(unapplied)}
        )

class ReceiptFeedView(APIView):
    """Recent fee payments, newest first: what the principal watches for
    "this student's fees have just been paid".

    ``?mode=online`` narrows it to payments made by parents through the portal.
    """

    permission_classes = [CanManageFees]

    def get(self, request):
        school = school_of(request)
        try:
            limit = max(1, min(int(request.query_params.get("limit", 20)), 100))
        except ValueError:
            limit = 20
        receipts = PaymentReceipt.objects.filter(school=school)
        mode = request.query_params.get("mode")
        if mode:
            receipts = receipts.filter(mode=mode)
        today = receipts.filter(created_at__date=timezone.localdate()).aggregate(
            count=Count("id"), total=Sum("amount")
        )
        rows = receipts.select_related(
            "enrolment__student", "enrolment__section__class_level", "paid_by"
        )[:limit]
        return Response(
            {
                "today": {"count": today["count"], "total": str((today["total"] or Decimal("0")).quantize(Decimal("0.01")))},
                "results": [services.receipt_row(r) for r in rows],
            }
        )
