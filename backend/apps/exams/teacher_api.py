"""Teacher endpoints: assigned papers, roster, marks entry, history."""

from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import TeacherAssignment
from apps.accounts.permissions import IsTeacher, can_mark_paper
from apps.core.tenancy import school_of
from apps.ingestion.sheets import SheetError
from apps.ingestion.validators import validate_spreadsheet

from .models import Exam, MarkEntry
from .services import marks as marks_service
from .services import paper_sheet

PAPER_RELATED = ("subject", "component__term", "section__class_level", "school")


def _paper(request, pk):
    paper = get_object_or_404(
        Exam.objects.select_related(*PAPER_RELATED), pk=pk, school=school_of(request)
    )
    if not can_mark_paper(request.user, paper):
        raise PermissionDenied("You are not assigned to this paper.")
    return paper


def _paper_payload(paper):
    return {
        "id": paper.pk,
        "subject": paper.subject.name,
        "subject_code": paper.subject.code,
        "exam_name": paper.component.name,
        "term_id": paper.component.term_id,
        "term": paper.component.term.name,
        "section": str(paper.section),
        "max_marks": str(paper.component.max_marks),
        "exam_date": paper.held_on,
        # Feedback only helps while a later exam can still be improved.
        "ai_analysis": paper.component.part == "internal",
        "locked": paper.status == Exam.Status.PUBLISHED,
    }


def _marks_response(call):
    """Runs a marks write and turns its failures into HTTP answers."""
    try:
        saved = call()
    except marks_service.MarksInvalid as exc:
        first = exc.errors[0]["message"] if exc.errors else str(exc)
        return Response({"detail": f"Nothing was saved. {first}", "errors": exc.errors}, status=400)
    except marks_service.MarksLocked as exc:
        return Response({"detail": str(exc)}, status=409)
    except SheetError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response({"saved": saved})


class PaperListView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request):
        school = school_of(request)
        assigned = set(
            TeacherAssignment.objects.filter(school=school, teacher=request.user).values_list(
                "academic_year_id", "section_id", "subject_id"
            )
        )
        papers = [
            p
            for p in Exam.objects.filter(
                school=school,
                academic_year__is_current=True,
                subject_id__in={subject for _, _, subject in assigned},
            )
            .select_related(*PAPER_RELATED)
            .annotate(marked=Count("mark_entries"))
            .order_by("component__term__sequence", "subject__code", "section__name", "component__sequence")
            if (p.academic_year_id, p.section_id, p.subject_id) in assigned
        ]
        students = {}
        for paper in papers:
            key = (paper.section_id, paper.subject_id)
            if key not in students:
                students[key] = marks_service.eligible_enrolments(paper).count()
        return Response(
            {
                "results": [
                    {**_paper_payload(p), "students": students[(p.section_id, p.subject_id)], "marked": p.marked}
                    for p in papers
                ]
            }
        )


class RosterView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        paper = _paper(request, pk)
        marks = {
            m.enrolment_id: m
            for m in MarkEntry.objects.filter(school=paper.school_id, exam=paper).annotate(
                revision_count=Count("revisions")
            )
        }
        rows = []
        for enrolment in marks_service.eligible_enrolments(paper):
            mark = marks.get(enrolment.id)
            rows.append(
                {
                    "student_id": enrolment.student_id,
                    "roll_no": enrolment.roll_number,
                    "admission_no": enrolment.student.admission_number,
                    "name": enrolment.student.full_name,
                    "mark_id": mark.pk if mark else None,
                    "marks": str(mark.marks_obtained) if mark and mark.marks_obtained is not None else None,
                    "revisions": mark.revision_count if mark else 0,
                    "updated_at": mark.updated_at if mark else None,
                }
            )
        return Response({"paper": _paper_payload(paper), "rows": rows})


class MarkEntryView(APIView):
    """One student's mark: {student_id, marks, reason?}."""

    permission_classes = [IsTeacher]

    def post(self, request, pk):
        paper = _paper(request, pk)
        row = {key: request.data.get(key) for key in ("student_id", "marks", "reason")}
        return _marks_response(lambda: marks_service.upsert_marks(request.user, paper, [row]))


class BulkMarkView(APIView):
    """Many at once, all or nothing: {rows: [{student_id, marks}], reason?}."""

    permission_classes = [IsTeacher]

    def post(self, request, pk):
        paper = _paper(request, pk)
        rows = request.data.get("rows")
        if not isinstance(rows, list) or not rows or len(rows) > 500:
            return Response({"detail": "Send 'rows' as a list of 1 to 500 entries."}, status=400)
        return _marks_response(
            lambda: marks_service.upsert_marks(request.user, paper, rows, request.data.get("reason"))
        )


class PaperTemplateView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        paper = _paper(request, pk)
        name = slugify(f"{paper.section.name} {paper.subject.code} {paper.component.name}") or "marks"
        response = HttpResponse(
            paper_sheet.template_bytes(paper),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
        return response


class PaperUploadView(APIView):
    permission_classes = [IsTeacher]
    throttle_scope = "uploads"

    def post(self, request, pk):
        paper = _paper(request, pk)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response({"detail": "Attach the marks sheet as 'file'."}, status=400)
        try:
            validate_spreadsheet(uploaded)
        except Exception as exc:  # Django ValidationError carries the message list
            return Response({"detail": " ".join(getattr(exc, "messages", [str(exc)]))}, status=400)
        return _marks_response(lambda: paper_sheet.import_sheet(request.user, paper, uploaded))


def _mark(request, pk):
    mark = get_object_or_404(
        MarkEntry.objects.select_related("enrolment", *(f"exam__{r}" for r in PAPER_RELATED)),
        pk=pk,
        school=school_of(request),
    )
    if not can_mark_paper(request.user, mark.exam):
        raise PermissionDenied("You are not assigned to this paper.")
    return mark


class MarkUpdateView(APIView):
    """Change a mark: {marks, reason}. The reason is mandatory."""

    permission_classes = [IsTeacher]

    def patch(self, request, pk):
        mark = _mark(request, pk)
        reason = marks_service.clean_reason(request.data.get("reason"))
        if reason is None:
            return Response(
                {"reason": [f"Give a reason of {marks_service.REASON_MIN} to "
                            f"{marks_service.REASON_MAX} characters."]},
                status=400,
            )
        row = {"student_id": mark.enrolment.student_id, "marks": request.data.get("marks")}
        return _marks_response(
            lambda: marks_service.upsert_marks(request.user, mark.exam, [row], reason)
        )


class MarkHistoryView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        mark = _mark(request, pk)
        return Response(
            {
                "results": [
                    {
                        "old_marks": str(r.old_marks) if r.old_marks is not None else None,
                        "new_marks": str(r.new_marks) if r.new_marks is not None else None,
                        "reason": r.reason,
                        "changed_by": (
                            (r.changed_by.get_full_name() or r.changed_by.username) if r.changed_by else None
                        ),
                        "changed_at": r.changed_at,
                    }
                    for r in mark.revisions.select_related("changed_by")
                ]
            }
        )
