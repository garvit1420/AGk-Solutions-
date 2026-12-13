"""Endpoints for students raising queries and teachers reviewing them."""

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent, IsTeacher, can_mark_paper
from apps.analysis import files
from apps.core.settings_registry import get_setting
from apps.core.tenancy import school_of
from apps.exams.models import Exam
from apps.exams.services.marks import MarksInvalid, eligible_enrolments
from apps.fees import student_payments
from apps.fees.gateway import GatewayError, get_gateway
from apps.fees.models import GatewayOrder
from apps.reports.college_api import visible_results
from apps.reports.models import SubjectResult
from apps.schools.models import Teacher
from apps.schools.profile_api import current_roll

from . import copies, services, triage
from .models import CopyGrant, QueryProof, ResultQuery

Kind, Status = ResultQuery.Kind, ResultQuery.Status


def _query_row(query):
    result = query.subject_result
    return {
        "id": query.pk,
        "kind": query.kind,
        "kind_label": query.get_kind_display(),
        "category": query.category,
        "category_label": query.category_label,
        "status": query.status,
        "status_label": query.get_status_display(),
        "subject": result.subject.name if result else None,
        "subject_code": result.subject.code if result else None,
        "semester": result.term_result.enrolment.section.class_level.number if result else None,
        "awaiting_payment": query.awaiting_payment,
        "created_at": query.created_at,
        "updated_at": query.updated_at,
    }


def _detail(query, own):
    return {
        **_query_row(query),
        "description": query.description,
        "reviewer_remark": query.reviewer_remark,
        "resolved_at": query.resolved_at,
        "proofs": [
            {"id": p.pk, "name": p.original_name, "mime": p.mime, "size": p.size_bytes}
            for p in query.proofs.all()
        ],
        "events": [
            {
                "from": e.from_status,
                "to": e.to_status,
                "remark": e.remark,
                "at": e.created_at,
                "by": (
                    "You" if own and e.by_user_id == query.student.user_id
                    else (e.by_user.get_full_name() or e.by_user.username) if e.by_user else "-"
                ),
            }
            for e in query.events.select_related("by_user")
        ],
    }


def _loaded(queries):
    return queries.select_related(
        "student__user",
        "fee_order",
        "subject_result__subject",
        "subject_result__term_result__enrolment__section__class_level",
    )


def _proof_response(query, proof_id):
    proof = get_object_or_404(QueryProof, pk=proof_id, query=query)
    path = settings.PRIVATE_MEDIA_ROOT / proof.stored_path
    response = FileResponse(path.open("rb"), content_type=proof.mime, filename=proof.original_name)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response


# --- Student ----------------------------------------------------------------


class _StudentView(APIView):
    permission_classes = [IsStudent]
    student_may_write = True

    def query(self, request, pk):
        return get_object_or_404(
            _loaded(ResultQuery.objects.filter(school=school_of(request), student=request.student)), pk=pk
        )


class NewQuerySerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=Kind.choices)
    category = serializers.CharField(max_length=30)
    subject_result_id = serializers.IntegerField(required=False)
    description = serializers.CharField(max_length=1000)


def _checkout(order):
    gateway = get_gateway()
    return {"key_id": gateway.key_id, "order_id": order.order_id, "amount": order.amount_paise, "currency": "INR"}


class MyQueryListView(_StudentView):
    parser_classes = [MultiPartParser, JSONParser]

    def get_throttles(self):
        self.throttle_scope = "queries" if self.request.method == "POST" else None
        return super().get_throttles()

    def get(self, request):
        school = school_of(request)
        queries = _loaded(ResultQuery.objects.filter(school=school, student=request.student))
        return Response(
            {
                "results": [_query_row(q) for q in queries],
                "options": {
                    "categories": {kind: labels for kind, labels in ResultQuery.CATEGORIES.items()},
                    "copy_view_enabled": get_setting(school, "copy_view.enabled"),
                    "reevaluation_fee_paise": get_setting(school, "queries.reevaluation_fee_paise"),
                    "window_days": get_setting(school, "queries.window_days"),
                },
            }
        )

    def post(self, request):
        school = school_of(request)
        serializer = NewQuerySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        kind = data["kind"]
        if data["category"] not in ResultQuery.CATEGORIES[kind]:
            return Response({"category": ["Choose a category from the list."]}, status=400)
        if kind == Kind.COPY_VIEW and not get_setting(school, "copy_view.enabled"):
            return Response({"detail": "Answer sheet viewing is not available."}, status=400)

        subject_result = None
        if kind != Kind.PROFILE_CORRECTION:
            if "subject_result_id" not in data:
                return Response({"subject_result_id": ["Choose a subject."]}, status=400)
            subject_result = get_object_or_404(
                SubjectResult.objects.select_related("term_result__enrolment", "subject"),
                pk=data["subject_result_id"],
                term_result__in=visible_results(request),
            )
            deadline = services.open_until(
                subject_result.term_result, get_setting(school, "queries.window_days")
            )
            if deadline is None:
                return Response({"detail": "Queries open once the result is published."}, status=400)
            if timezone.now() > deadline:
                return Response({"detail": "The time to raise a query on this result has passed."}, status=400)

        uploads = request.FILES.getlist("proofs")
        if len(uploads) > services.MAX_PROOFS:
            return Response({"proofs": [f"Attach at most {services.MAX_PROOFS} files."]}, status=400)
        try:
            checked = [files.inspect(f, "proofs", services.MAX_PROOF_MB) for f in uploads]
        except files.UploadRejected as exc:
            return Response({exc.field: [str(exc)]}, status=400)

        fee = get_setting(school, "queries.reevaluation_fee_paise") if kind == Kind.REEVALUATION else 0
        with transaction.atomic():
            # Serialise this student's submissions so two cannot both pass the check.
            type(request.student).objects.select_for_update().get(pk=request.student.pk)
            if ResultQuery.objects.filter(
                school=school,
                student=request.student,
                subject_result=subject_result,
                kind=kind,
                status__in=ResultQuery.OPEN,
            ).exists():
                return Response({"detail": "You already have an open query of this kind here."}, status=400)

            order = checkout = None
            if fee:
                gateway = get_gateway()
                if gateway.needs_checkout:
                    try:
                        checkout = gateway.create_order(
                            amount=student_payments.rupees(fee),
                            receipt=f"reeval{subject_result.pk}",
                            notes={"student": str(request.student.pk)},
                        )
                    except GatewayError as exc:
                        return Response({"detail": str(exc)}, status=502)
                order = GatewayOrder.objects.create(
                    school=school,
                    student=request.student,
                    enrolment=subject_result.term_result.enrolment,
                    purpose=GatewayOrder.Purpose.REEVALUATION,
                    order_id=checkout["order_id"] if checkout else f"sim_order_{timezone.now():%H%M%S%f}",
                    amount_paise=fee,
                )
                if not gateway.needs_checkout:
                    charge = gateway.charge(
                        amount=student_payments.rupees(fee), payer=request.user, description="Re-evaluation"
                    )
                    order = student_payments.record_order_payment(
                        order.pk, charge.reference, fee, is_demo=True, user=request.user
                    )

            query = ResultQuery.objects.create(
                school=school,
                student=request.student,
                kind=kind,
                category=data["category"],
                description=data["description"],
                subject_result=subject_result,
                fee_order=order,
            )
            assignment = services.subject_teachers(query).first()
            if assignment is not None and kind in services.SUBJECT_KINDS:
                query.assigned_teacher = Teacher.objects.filter(school=school, user=assignment.teacher_id).first()
                query.save(update_fields=["assigned_teacher", "updated_at"])
            for item in checked:
                services.store_proof(query, item)
            services.record(query, "", Status.SUBMITTED, request.user)

        triage.start(query.pk)
        row = _query_row(self.query(request, query.pk))
        return Response({**row, "checkout": checkout}, status=201)


class MyQueryDetailView(_StudentView):
    def get(self, request, pk):
        query = self.query(request, pk)
        checkout = None
        if query.awaiting_payment and query.status == Status.SUBMITTED and get_gateway().needs_checkout:
            checkout = _checkout(query.fee_order)
        grants = []
        if get_setting(school_of(request), "copy_view.enabled"):
            for grant in query.grants.filter(expires_at__gt=timezone.now()).select_related("paper__component"):
                source = copies.source_of(query.student_id, grant.paper)
                if source:
                    grants.append(
                        {"id": grant.pk, "paper": grant.paper.component.name, "pages": source[2],
                         "expires_at": grant.expires_at}
                    )
        return Response({**_detail(query, own=True), "checkout": checkout, "copies": grants})


class MyQueryWithdrawView(_StudentView):
    def post(self, request, pk):
        with transaction.atomic():
            query = self.query(request, pk)
            ResultQuery.objects.select_for_update().get(pk=query.pk)
            query.refresh_from_db(fields=["status"])
            if query.status != Status.SUBMITTED:
                return Response({"detail": "Only a query not yet picked up can be withdrawn."}, status=400)
            services.move(query, Status.WITHDRAWN, request.user)
        return Response(_detail(self.query(request, pk), own=True))


class VerifyQueryFeeSerializer(serializers.Serializer):
    payment_id = serializers.CharField(max_length=60)
    signature = serializers.CharField(max_length=200)


class MyQueryVerifyFeeView(_StudentView):
    throttle_scope = "payments"

    def post(self, request, pk):
        query = self.query(request, pk)
        serializer = VerifyQueryFeeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = query.fee_order
        gateway = get_gateway()
        if order is None or not gateway.needs_checkout:
            return Response({"detail": "There is nothing to verify."}, status=400)
        try:
            remote = gateway.verify(order_id=order.order_id, **serializer.validated_data)
        except GatewayError as exc:
            return Response({"detail": str(exc)}, status=502)
        if remote is None or remote.get("status") != "paid" or int(remote.get("amount_paid") or 0) < order.amount_paise:
            return Response({"detail": "The payment could not be verified."}, status=400)
        student_payments.record_order_payment(
            order.pk, serializer.validated_data["payment_id"], int(remote["amount_paid"]), user=request.user
        )
        return Response(_detail(self.query(request, pk), own=True))


class MyQueryProofView(_StudentView):
    def get(self, request, pk, proof_id):
        return _proof_response(self.query(request, pk), proof_id)


class MyCopyPageView(_StudentView):
    def get(self, request, grant_id, number):
        school = school_of(request)
        if not get_setting(school, "copy_view.enabled"):
            raise Http404("Answer sheet viewing is switched off.")
        grant = get_object_or_404(
            CopyGrant.objects.select_related("paper"),
            pk=grant_id, school=school, student=request.student, expires_at__gt=timezone.now(),
        )
        source = copies.source_of(request.student.pk, grant.paper)
        enrolment = current_roll(request.student)
        label = f"Roll {enrolment.roll_number if enrolment else '-'}  {timezone.localdate():%d %b %Y}"
        png = copies.page_png(source, number, label) if source else None
        if png is None:
            raise Http404("No such page.")
        response = HttpResponse(png, content_type="image/png")
        response["Cache-Control"] = "no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = "inline"
        return response


class ScannedCopyView(APIView):
    """A teacher adds the scanned sheet of one student for a paper they mark."""

    permission_classes = [IsTeacher]
    parser_classes = [MultiPartParser]

    def paper(self, request, pk):
        paper = get_object_or_404(Exam.objects.select_related("subject"), pk=pk, school=school_of(request))
        if not can_mark_paper(request.user, paper):
            raise PermissionDenied("You are not assigned to this paper.")
        return paper

    def get(self, request, pk):
        paper = self.paper(request, pk)
        have = set(paper.scanned_copies.values_list("student_id", flat=True))
        return Response(
            {
                "enabled": get_setting(school_of(request), "copy_view.enabled"),
                "students": [
                    {"roll_no": e.roll_number, "name": e.student.full_name, "uploaded": e.student_id in have}
                    for e in eligible_enrolments(paper)
                ],
            }
        )

    def post(self, request, pk):
        paper = self.paper(request, pk)
        school = school_of(request)
        if not get_setting(school, "copy_view.enabled"):
            return Response({"detail": "Answer sheet viewing is switched off."}, status=400)
        roll = request.data.get("roll_no", "")
        student = next((e.student for e in eligible_enrolments(paper) if str(e.roll_number) == roll), None)
        if student is None:
            return Response({"roll_no": ["No student in this section has that roll number."]}, status=400)
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"file": ["Attach the scanned sheet."]}, status=400)
        try:
            checked = files.inspect(upload, "file", get_setting(school, "analysis.max_file_mb"))
        except files.UploadRejected as exc:
            return Response({exc.field: [str(exc)]}, status=400)
        copies.store_copy(paper, student, checked, request.user)
        return Response({"uploaded": True}, status=201)


# --- Reviewer ---------------------------------------------------------------


class _ReviewView(APIView):
    permission_classes = [IsTeacher]

    def query(self, request, pk):
        return get_object_or_404(_loaded(services.inbox(request.teacher)), pk=pk)

    def payload(self, request, query):
        teacher = request.teacher
        student = query.student
        enrolment = query.subject_result.term_result.enrolment if query.subject_result else None
        return {
            **_detail(query, own=False),
            "student": {
                "name": student.full_name,
                "roll_no": (enrolment or student.enrolments.order_by("-academic_year__start_date").first()).roll_number
                if (enrolment or student.enrolments.exists())
                else None,
                "admission_number": student.admission_number,
            },
            "papers": [
                {
                    "id": paper.pk,
                    "name": paper.component.name,
                    "max_marks": float(paper.component.max_marks),
                    "marks": None if mark is None or mark.marks_obtained is None else float(mark.marks_obtained),
                    "absent": bool(mark and mark.is_absent),
                }
                for paper, mark in services.papers_of(query)
            ],
            "next_statuses": services.next_statuses(teacher, query),
            "triage": query.triage,
            "can_correct_marks": (
                query.status == Status.UNDER_REVIEW and query.kind in services.SUBJECT_KINDS
            ),
        }


class QueryInboxView(_ReviewView):
    def get(self, request):
        queries = _loaded(services.inbox(request.teacher))
        for param, field in (("status", "status"), ("kind", "kind"), ("subject", "subject_result__subject_id")):
            value = request.query_params.get(param)
            if value:
                if param == "subject" and not value.isdigit():
                    return Response({"subject": ["Must be a subject id."]}, status=400)
                queries = queries.filter(**{field: value})
        rows = [
            {**_query_row(q), "student": q.student.full_name, "admission_number": q.student.admission_number}
            for q in queries[:300]
        ]
        subjects = {
            (pk, name)
            for pk, name in services.inbox(request.teacher)
            .filter(subject_result__isnull=False)
            .values_list("subject_result__subject_id", "subject_result__subject__name")
        }
        return Response(
            {
                "results": rows,
                "subjects": [{"id": pk, "name": name} for pk, name in sorted(subjects, key=lambda s: s[1])],
                "is_exam_cell": request.teacher.is_exam_cell,
            }
        )


class QueryReviewView(_ReviewView):
    def get(self, request, pk):
        return Response(self.payload(request, self.query(request, pk)))


class StatusSerializer(serializers.Serializer):
    to_status = serializers.ChoiceField(choices=[Status.UNDER_REVIEW, Status.RESOLVED, Status.REJECTED])
    remark = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class QueryStatusView(_ReviewView):
    def post(self, request, pk):
        serializer = StatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        to_status, remark = serializer.validated_data["to_status"], serializer.validated_data["remark"].strip()
        with transaction.atomic():
            query = self.query(request, pk)
            ResultQuery.objects.select_for_update().get(pk=query.pk)
            query.refresh_from_db(fields=["status"])
            if not services.may_act(request.teacher, query):
                return Response({"detail": "Only the exam cell can act on this query."}, status=403)
            if to_status not in services.TRANSITIONS.get(query.status, ()):
                return Response({"detail": f"A {query.get_status_display().lower()} query cannot do that."}, status=400)
            if to_status in (Status.RESOLVED, Status.REJECTED) and not remark:
                return Response({"remark": ["Write a remark the student will see."]}, status=400)
            if to_status == Status.UNDER_REVIEW:
                query.assigned_teacher = request.teacher
            if to_status == Status.RESOLVED and query.kind == Kind.COPY_VIEW:
                papers = [paper for paper, _ in services.papers_of(query)]
                if not copies.grant(query, papers):
                    return Response(
                        {"detail": "No scanned answer sheet yet. Upload one on the paper page first."},
                        status=400,
                    )
            services.move(query, to_status, request.user, remark)
        return Response(self.payload(request, self.query(request, pk)))


class ResolveSerializer(serializers.Serializer):
    paper_id = serializers.IntegerField()
    new_marks = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0)
    remark = serializers.CharField(max_length=500, min_length=1)


class QueryResolveMarksView(_ReviewView):
    def post(self, request, pk):
        serializer = ResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        query = self.query(request, pk)
        paper = next((p for p, _ in services.papers_of(query) if p.pk == data["paper_id"]), None)
        if paper is None:
            return Response({"paper_id": ["That paper is not part of this subject."]}, status=400)
        try:
            services.resolve_with_marks(request.teacher, query, paper, data["new_marks"], data["remark"])
        except services.NotAllowed as exc:
            return Response({"detail": str(exc)}, status=400)
        except MarksInvalid as exc:
            return Response({"new_marks": [e["message"] for e in exc.errors]}, status=400)
        return Response(self.payload(request, self.query(request, pk)))


class QueryReviewProofView(_ReviewView):
    def get(self, request, pk, proof_id):
        return _proof_response(self.query(request, pk), proof_id)
