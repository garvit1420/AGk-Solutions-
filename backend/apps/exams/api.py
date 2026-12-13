from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.api import resolve_term
from apps.academics.models import TeacherAssignment
from apps.accounts.constants import Role
from apps.api.permissions import IsSchoolStaff
from apps.core.tenancy import school_of
from apps.ingestion.sheets import SheetError
from apps.ingestion.validators import validate_spreadsheet
from apps.schools.models import Enrolment
from apps.schools.visibility import is_teacher, own_class_only

from . import services
from .models import Exam, ExamAttendance, MarkEntry


def exam_counts(exam_ids):
    """Attendance, present and marks counts per exam, in two grouped queries.

    Counting both related tables in one annotated query would join them, so
    each exam would expand to attendance x marks rows (tens of millions for a
    whole school). Grouping each table separately keeps it linear.
    """
    counts = {exam_id: {"attendance": 0, "present": 0, "marks": 0} for exam_id in exam_ids}
    for row in (
        ExamAttendance.objects.filter(exam_id__in=exam_ids)
        .values("exam_id")
        .annotate(n=Count("id"), present=Count("id", filter=Q(presence=ExamAttendance.Presence.PRESENT)))
    ):
        counts[row["exam_id"]].update(attendance=row["n"], present=row["present"])
    for row in MarkEntry.objects.filter(exam_id__in=exam_ids).values("exam_id").annotate(n=Count("id")):
        counts[row["exam_id"]]["marks"] = row["n"]
    return counts


def _exam_for(request, pk):
    return get_object_or_404(
        Exam.objects.select_related(
            "subject", "component__term", "section__class_level", "academic_year", "school"
        ),
        pk=pk,
        school=school_of(request),
    )


def _require_edit(request, exam):
    if not services.can_edit_exam(request.user, exam):
        raise PermissionDenied("You are not assigned to this subject and section.")


def _require_read(request, exam):
    """Teachers may only open their own papers; the office may open any."""
    if is_teacher(request.user):
        _require_edit(request, exam)


class ExamListView(APIView):
    """Exams of a term with upload progress, optionally only the user's own."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        exams = (
            Exam.objects.filter(school=school, component__term=term)
            .select_related("subject", "component", "section__class_level", "section__class_teacher")
            .order_by("section__class_level__number", "section__name", "subject__display_order", "component__sequence")
        )
        section = request.query_params.get("section")
        if section:
            exams = exams.filter(section_id=section)
        class_level = request.query_params.get("class_level")
        if class_level:
            exams = exams.filter(section__class_level_id=class_level)

        assignments = {
            (a.section_id, a.subject_id): a.teacher
            for a in TeacherAssignment.objects.filter(
                school=school, academic_year=term.exam_scheme.academic_year
            ).select_related("teacher")
        }
        if request.query_params.get("mine") == "1":
            mine = {k for k, teacher in assignments.items() if teacher.id == request.user.id}
            is_class_teacher = request.user.role == Role.CLASS_TEACHER
            # A class teacher's own papers are the subjects they teach plus every paper of
            # the section they are in charge of.
            exams = [
                e
                for e in exams
                if (e.section_id, e.subject_id) in mine
                or (is_class_teacher and e.section.class_teacher_id == request.user.id)
            ]

        enrolled = dict(
            Enrolment.objects.filter(
                school=school,
                academic_year=term.exam_scheme.academic_year,
                status=Enrolment.Status.ACTIVE,
            )
            .values("section_id")
            .annotate(n=Count("id"))
            .values_list("section_id", "n")
        )

        exams = list(exams)
        counts = exam_counts([e.id for e in exams])
        user = request.user
        is_school_admin = user.role in (Role.ADMIN, Role.PRINCIPAL)

        results = []
        for exam in exams:
            teacher = assignments.get((exam.section_id, exam.subject_id))
            # Same rule as services.can_edit_exam, computed from data already
            # loaded rather than one query per row.
            can_edit = (
                is_school_admin
                or (user.role == Role.CLASS_TEACHER and exam.section.class_teacher_id == user.id)
                or (teacher is not None and teacher.id == user.id)
            )
            results.append(
                {
                    "id": exam.id,
                    "subject": exam.subject.name,
                    "subject_code": exam.subject.code,
                    "component": exam.component.name,
                    "max_marks": str(exam.component.max_marks),
                    "section_id": exam.section_id,
                    "section": str(exam.section),
                    "class_number": exam.section.class_level.number,
                    "held_on": exam.held_on,
                    "status": exam.status,
                    "status_label": exam.get_status_display(),
                    "teacher": teacher.get_full_name() if teacher else None,
                    "enrolled": enrolled.get(exam.section_id, 0),
                    "attendance_count": counts[exam.id]["attendance"],
                    "marks_count": counts[exam.id]["marks"],
                    "can_edit": can_edit,
                }
            )
        return Response({"term": term.pk, "results": results})


class ExamSheetView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request, pk):
        exam = _exam_for(request, pk)
        _require_read(request, exam)
        return Response(
            {
                "exam": {
                    "id": exam.id,
                    "subject": exam.subject.name,
                    "component": exam.component.name,
                    "term": exam.component.term.name,
                    "term_id": exam.component.term_id,
                    "section": str(exam.section),
                    "max_marks": str(exam.component.max_marks),
                    "status": exam.status,
                    "status_label": exam.get_status_display(),
                    "locked": exam.status == Exam.Status.PUBLISHED,
                    "can_edit": services.can_edit_exam(request.user, exam),
                },
                "rows": services.exam_sheet_rows(exam),
            }
        )


class ExamTemplateView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request, pk):
        exam = _exam_for(request, pk)
        _require_read(request, exam)
        filename = slugify(f"{exam.section} {exam.subject.code} {exam.component.name}") or "marks"
        response = HttpResponse(
            services.template_bytes(exam),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}.xlsx"'
        return response


class ExamUploadView(APIView):
    permission_classes = [IsSchoolStaff]
    throttle_scope = "uploads"

    def post(self, request, pk):
        exam = _exam_for(request, pk)
        _require_edit(request, exam)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response({"detail": "Attach the marks sheet as 'file'."}, status=400)
        try:
            validate_spreadsheet(uploaded)
        except Exception as exc:  # Django ValidationError carries the message list
            messages = getattr(exc, "messages", [str(exc)])
            return Response({"detail": " ".join(messages)}, status=400)

        try:
            batch, result = services.import_exam_sheet(exam, uploaded, request.user)
        except services.ExamLocked as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except SheetError as exc:
            return Response({"detail": str(exc)}, status=400)

        body = {
            "batch": batch.pk,
            "status": batch.status,
            "rows_total": result.rows_total,
            "rows_imported": result.rows_imported,
            "errors": result.errors,
        }
        return Response(body, status=400 if result.errors else 200)


class RecordEntrySerializer(serializers.Serializer):
    enrolment = serializers.IntegerField()
    presence = serializers.ChoiceField(choices=ExamAttendance.Presence.choices)
    marks = serializers.CharField(allow_blank=True, allow_null=True, required=False, max_length=12)


class ExamRecordView(APIView):
    """Corrects a single student's attendance and marks."""

    permission_classes = [IsSchoolStaff]

    def post(self, request, pk):
        exam = _exam_for(request, pk)
        _require_edit(request, exam)
        serializer = RecordEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        enrolment = get_object_or_404(
            Enrolment,
            pk=data["enrolment"],
            school=exam.school,
            section=exam.section,
            academic_year=exam.academic_year,
        )
        try:
            before, after = services.record_entry(
                exam, enrolment, data["presence"], data.get("marks"), request.user
            )
        except services.ExamLocked as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except ValueError as exc:
            return Response({"marks": [str(exc)]}, status=400)
        return Response({"before": before, "after": after})


class ExamPendingTeachersView(APIView):
    """Teachers with exams in the term that are not fully uploaded."""

    permission_classes = [IsSchoolStaff]

    def get(self, request):
        school = school_of(request)
        term = resolve_term(request)
        year = term.exam_scheme.academic_year
        enrolled = dict(
            Enrolment.objects.filter(school=school, academic_year=year, status=Enrolment.Status.ACTIVE)
            .values("section_id")
            .annotate(n=Count("id"))
            .values_list("section_id", "n")
        )
        exams = list(
            Exam.objects.filter(school=school, component__term=term).select_related(
                "subject", "component", "section__class_level"
            )
        )
        own = own_class_only(school, request.user)
        if own is not None:
            exams = [e for e in exams if e.section_id in own]
        counts = exam_counts([e.id for e in exams])
        teachers = {
            (a.section_id, a.subject_id): a.teacher
            for a in TeacherAssignment.objects.filter(school=school, academic_year=year).select_related("teacher")
        }
        pending = {}
        for exam in exams:
            expected = enrolled.get(exam.section_id, 0)
            attendance, marks = counts[exam.id]["attendance"], counts[exam.id]["marks"]
            if attendance >= expected and marks >= attendance:
                continue
            teacher = teachers.get((exam.section_id, exam.subject_id))
            key = teacher.id if teacher else 0
            entry = pending.setdefault(
                key,
                {
                    "teacher_id": teacher.id if teacher else None,
                    "teacher": teacher.get_full_name() if teacher else "Unassigned",
                    "phone": teacher.phone if teacher else "",
                    "exams": [],
                },
            )
            entry["exams"].append(
                {
                    "id": exam.id,
                    "label": f"{exam.subject.name} {exam.component.name} ({exam.section})",
                    "enrolled": expected,
                    "attendance_count": attendance,
                    "marks_count": marks,
                }
            )
        rows = sorted(pending.values(), key=lambda r: (-len(r["exams"]), r["teacher"]))
        return Response({"term": term.pk, "results": rows})
