"""Study analysis endpoints. Students only, and only their own."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent
from apps.audit.models import AuditLog
from apps.core.settings_registry import load_settings
from apps.core.tenancy import school_of
from apps.exams.models import Exam
from apps.reports.college_api import my_subjects
from apps.schools.models import Enrolment

from . import files, pipeline, runner
from .llm import provider as providers
from .models import StudentWeakness, StudyAnalysis, StudyUpload
from .serializers import AnalysisDetailSerializer, AnalysisSummarySerializer, WeaknessSerializer


class Unavailable(APIException):
    status_code = 503
    default_detail = "AI study analysis is not available."


class DailyCapReached(APIException):
    status_code = 429
    default_detail = "You have used today's analyses. Try again tomorrow."


class StudentView(APIView):
    permission_classes = [IsStudent]
    student_may_write = True

    def mine(self):
        return StudyAnalysis.objects.filter(
            school=school_of(self.request), student=self.request.student
        ).select_related("subject")


def _used_today(student):
    """Counted from the audit log, so deleting an analysis does not free a slot."""
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return AuditLog.objects.filter(
        school=student.school_id,
        action=AuditLog.Action.ANALYSIS_RUN,
        created_at__gte=start,
        after__student_id=student.pk,
        after__status=StudyAnalysis.Status.QUEUED,
    ).count()


def _id_field(data, name, required=True):
    raw = str(data.get(name) or "").strip()
    if not raw and not required:
        return None
    if not raw.isdigit():
        raise ValidationError({name: ["Choose a valid value."]})
    return int(raw)


class AnalysisListView(StudentView):
    parser_classes = [MultiPartParser]

    def get(self, request):
        return Response({"results": AnalysisSummarySerializer(self.mine()[:100], many=True).data})

    def post(self, request):
        school = school_of(request)
        student = request.student
        config = load_settings(school)
        reason = providers.unavailable_reason(config)
        if reason:
            raise Unavailable(reason)
        if _used_today(student) >= config["analysis.daily_cap"]:
            raise DailyCapReached

        subject = my_subjects(student).filter(pk=_id_field(request.data, "subject_id")).first()
        if subject is None:
            raise ValidationError({"subject_id": ["Choose one of your department's subjects."]})
        paper = None
        paper_id = _id_field(request.data, "paper_id", required=False)
        if paper_id is not None:
            sections = Enrolment.objects.filter(student=student).values("section_id")
            paper = Exam.objects.filter(
                pk=paper_id, school=school, subject=subject, section_id__in=sections
            ).first()
            if paper is None:
                raise ValidationError({"paper_id": ["That paper is not one of yours for this subject."]})

        question = request.FILES.getlist("question_paper")
        answers = request.FILES.getlist("answer_sheet")
        if len(question) != 1:
            raise ValidationError({"question_paper": ["Attach exactly one question paper."]})
        if not 1 <= len(answers) <= files.MAX_ANSWER_FILES:
            raise ValidationError(
                {"answer_sheet": [f"Attach 1 to {files.MAX_ANSWER_FILES} answer sheet files."]}
            )
        try:
            max_mb = config["analysis.max_file_mb"]
            checked = [(StudyUpload.Kind.QUESTION_PAPER, 1, files.inspect(question[0], "question_paper", max_mb))]
            checked += [
                (StudyUpload.Kind.ANSWER_SHEET, n, files.inspect(f, "answer_sheet", max_mb))
                for n, f in enumerate(answers, start=1)
            ]
        except files.UploadRejected as exc:
            raise ValidationError({exc.field: [str(exc)]}) from None
        pages = sum(item.pages for _, _, item in checked)
        if pages > config["analysis.max_pages"]:
            raise ValidationError(
                {"detail": f"{pages} pages is more than the limit of {config['analysis.max_pages']}."}
            )

        with transaction.atomic():
            analysis = StudyAnalysis.objects.create(
                school=school, student=student, subject=subject, paper=paper,
                provider=config["ai.provider"], model=config["ai.model"],
            )
            for kind, sequence, item in checked:
                StudyUpload.objects.create(
                    school=school, analysis=analysis, kind=kind, sequence=sequence,
                    stored_path=files.store(analysis.pk, item), original_name=item.name,
                    mime=item.mime, size_bytes=len(item.data), pages=item.pages,
                )
            pipeline.audit(analysis, StudyAnalysis.Status.QUEUED, request.user)
        runner.start(analysis.pk)
        analysis.refresh_from_db()
        return Response({"id": analysis.pk, "status": analysis.status}, status=202)


class AnalysisDetailView(StudentView):
    def get(self, request, pk):
        analysis = get_object_or_404(self.mine().prefetch_related("steps"), pk=pk)
        return Response(AnalysisDetailSerializer(analysis).data)

    def delete(self, request, pk):
        analysis = get_object_or_404(self.mine(), pk=pk)
        files.delete_files(analysis.uploads.all())
        analysis.delete()
        return Response(status=204)


class AnalysisCancelView(StudentView):
    def post(self, request, pk):
        analysis = get_object_or_404(self.mine(), pk=pk)
        if analysis.is_finished:
            return Response({"detail": "This analysis has already finished."}, status=409)
        StudyAnalysis.objects.filter(pk=analysis.pk).update(cancel_requested=True)
        # A queued run has not started, so it can be closed at once.
        closed = StudyAnalysis.objects.filter(pk=analysis.pk, status=StudyAnalysis.Status.QUEUED).update(
            status=StudyAnalysis.Status.CANCELLED, finished_at=timezone.now()
        )
        if closed:
            files.delete_files(analysis.uploads.all())
        analysis.refresh_from_db()
        return Response({"id": analysis.pk, "status": analysis.status, "cancel_requested": True})


class WeaknessListView(StudentView):
    def get(self, request):
        rows = StudentWeakness.objects.filter(
            school=school_of(request), student=request.student
        ).select_related("subject")
        subject = request.query_params.get("subject")
        if subject:
            rows = rows.filter(subject_id=_id_field(request.query_params, "subject"))
        return Response({"results": WeaknessSerializer(rows[:100], many=True).data})
