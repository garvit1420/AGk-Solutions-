"""College-model result endpoints.

Student endpoints never take a student id: everything is filtered by the
student linked to the signed-in user.
"""

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import Subject, TeacherAssignment, Term
from apps.accounts.permissions import IsStudent, IsTeacher
from apps.audit.models import AuditLog
from apps.core.settings_registry import get_setting
from apps.core.tenancy import school_of
from apps.exams.models import Exam, MarkEntry
from apps.fees.services import total_outstanding
from apps.fees.student_api import current_enrolment
from apps.schools.models import Enrolment

from .models import TermResult
from .services import stats, tabulation
from .services.compute import compute_results


def results_on_hold(school, student):
    """Whether unpaid fees currently hide this student's results from them."""
    if not (get_setting(school, "fees.block_results") and get_setting(school, "feature.fees")):
        return False
    enrolment = current_enrolment(student)
    return bool(enrolment and total_outstanding(school, enrolment) > 0)


def visible_results(request):
    """The signed-in student's results that they are allowed to see."""
    school = school_of(request)
    if results_on_hold(school, request.student):
        raise PermissionDenied("Your results are on hold until your fee dues are cleared.")
    results = TermResult.objects.filter(
        school=school, enrolment__student=request.student
    ).select_related("term", "school")
    if not get_setting(school, "result.show_unpublished_to_students"):
        results = results.filter(status=TermResult.Status.PUBLISHED)
    return results


def _result_for_term(request):
    results = visible_results(request)
    raw = request.query_params.get("term")
    if raw:
        if not raw.isdigit():
            raise ValidationError({"term": "Must be a term id."})
        results = results.filter(term_id=int(raw))
    result = results.order_by("-term__exam_scheme__academic_year__start_date", "-term__sequence").first()
    if result is None:
        raise NotFound("No result is available yet.")
    return result


class MyTermsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        rows = visible_results(request).order_by(
            "-term__exam_scheme__academic_year__start_date", "-term__sequence"
        )
        return Response({"results": [{"id": r.term_id, "name": r.term.name} for r in rows]})


class MyStatsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(stats.student_stats(_result_for_term(request), request.student))


class MySemestersView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response({"results": tabulation.semesters(visible_results(request))})


class MyTabulationView(APIView):
    """The marks table of one semester, with averages and open backlogs."""

    permission_classes = [IsStudent]

    def get(self, request):
        raw = request.query_params.get("semester")
        if raw and not raw.isdigit():
            raise ValidationError({"semester": "Must be a semester number."})
        # A draft result follows the marks as they are entered. A published one
        # changes only when the principal computes it again.
        stale = visible_results(request).filter(stale=True).exclude(status=TermResult.Status.PUBLISHED)
        for term_id in set(stale.values_list("term_id", flat=True)):
            compute_results(term_id, student_id=request.student.pk)
        sheet = tabulation.tabulation(
            visible_results(request),
            int(raw) if raw else None,
            get_setting(school_of(request), "grading.backlog_counts_in_sgpa"),
            get_setting(school_of(request), "queries.window_days"),
        )
        if sheet is None:
            raise NotFound("No result is available yet.")
        return Response(sheet)


def my_subjects(student):
    """The subjects of the student's department and semester."""
    subjects = Subject.objects.filter(
        school=student.school_id, department=student.department_id, is_active=True
    )
    if student.semester:
        subjects = subjects.filter(class_level__number=student.semester)
    return subjects.order_by("display_order", "name")


class MySubjectsView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        return Response(
            {"results": [{"id": s.pk, "code": s.code, "name": s.name} for s in my_subjects(request.student)]}
        )


class MySubjectDetailView(APIView):
    """My marks in one subject, paper by paper."""

    permission_classes = [IsStudent]

    def get(self, request, pk):
        subject = get_object_or_404(
            Subject, pk=pk, school=school_of(request), department=request.student.department_id
        )
        result = _result_for_term(request)
        enrolment = Enrolment.objects.get(pk=result.enrolment_id)
        papers = (
            Exam.objects.filter(
                school=result.school_id,
                section=enrolment.section_id,
                subject=subject,
                component__term=result.term_id,
            )
            .select_related("component")
            .order_by("component__sequence")
        )
        marks = {
            m.exam_id: m.marks_obtained
            for m in MarkEntry.objects.filter(enrolment=enrolment, exam__in=papers, is_absent=False)
        }
        return Response(
            {
                "subject": {"id": subject.pk, "code": subject.code, "name": subject.name},
                "term": {"id": result.term_id, "name": result.term.name},
                "papers": [
                    {
                        "id": p.pk,
                        "exam_name": p.component.name,
                        "exam_date": p.held_on,
                        "max_marks": float(p.component.max_marks),
                        "marks": float(marks[p.pk]) if marks.get(p.pk) is not None else None,
                    }
                    for p in papers
                ],
            }
        )


def _teacher_section_ids(request):
    return set(
        TeacherAssignment.objects.filter(
            school=school_of(request), teacher=request.user
        ).values_list("section_id", flat=True)
    )


class TeacherResultsView(APIView):
    """Computed results of the students in the sections this teacher teaches."""

    permission_classes = [IsTeacher]

    def get(self, request):
        school = school_of(request)
        results = TermResult.objects.filter(
            school=school, enrolment__section_id__in=_teacher_section_ids(request)
        )
        terms = list(
            Term.objects.filter(pk__in=results.values("term_id"))
            .order_by("-exam_scheme__academic_year__start_date", "-sequence")
            .values("id", "name")
        )
        raw = request.query_params.get("term")
        if raw and not raw.isdigit():
            raise ValidationError({"term": "Must be a term id."})
        term_id = int(raw) if raw else (terms[0]["id"] if terms else None)
        rows = results.filter(term_id=term_id).select_related(
            "enrolment__student", "enrolment__section"
        ).order_by("enrolment__section__name", "enrolment__roll_number")
        return Response(
            {
                "term": term_id,
                "terms": terms,
                "results": [
                    {
                        "id": r.pk,
                        "name": r.enrolment.student.full_name,
                        "roll_no": r.enrolment.roll_number,
                        "section": r.enrolment.section.name,
                        "total": str(r.total_obtained),
                        "max_total": str(r.total_max),
                        "percentage": str(r.percent),
                        "grade": r.grade,
                        "dept_rank": r.dept_rank,
                        "college_rank": r.college_rank,
                        "missing_papers": r.missing_papers,
                        "status": r.status,
                        "stale": r.stale,
                        "feedback": r.feedback,
                        "feedback_edited": r.feedback_edited,
                    }
                    for r in rows
                ],
            }
        )


class FeedbackSerializer(serializers.Serializer):
    feedback = serializers.CharField(max_length=1500)


class ResultFeedbackView(APIView):
    permission_classes = [IsTeacher]

    def patch(self, request, pk):
        school = school_of(request)
        result = get_object_or_404(
            TermResult.objects.select_related("enrolment__student"), pk=pk, school=school
        )
        if result.enrolment.section_id not in _teacher_section_ids(request):
            raise PermissionDenied("You do not teach this student.")
        serializer = FeedbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before = result.feedback
        result.feedback = serializer.validated_data["feedback"]
        result.feedback_edited = True
        result.save(update_fields=["feedback", "feedback_edited", "updated_at"])
        AuditLog.objects.create(
            school=school,
            actor=request.user,
            action=AuditLog.Action.FEEDBACK_EDITED,
            summary=f"Feedback edited for result {result.pk}",
            target_model="reports.TermResult",
            target_id=str(result.pk),
            before={"feedback": before},
            after={"feedback": result.feedback},
        )
        return Response({"id": result.pk, "feedback": result.feedback, "feedback_edited": True})
