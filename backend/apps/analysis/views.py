"""Study analysis endpoints.

A teacher uploads one question paper and a sheet per student for a paper they
mark, reviews what the model made of it and releases it. Students only read
their own released feedback; they upload nothing.
"""

import re
from collections import defaultdict
from pathlib import Path

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent, IsTeacher, can_mark_paper
from apps.core.settings_registry import load_settings
from apps.core.tenancy import school_of
from apps.exams.models import Exam
from apps.exams.services.marks import eligible_enrolments

from . import files, pipeline, release, runner
from .llm import provider as providers
from .models import AnalysisBatch, StudentWeakness, StudyAnalysis, StudyUpload
from .serializers import StepSerializer, WeaknessSerializer

Status = StudyAnalysis.Status


class Unavailable(APIException):
    status_code = 503
    default_detail = "AI study analysis is not available."


class DailyCapReached(APIException):
    status_code = 429
    default_detail = "You have used today's analysis batches. Try again tomorrow."


def _paper(request, pk):
    paper = get_object_or_404(
        Exam.objects.select_related("subject", "component", "section"), pk=pk, school=school_of(request)
    )
    if not can_mark_paper(request.user, paper):
        raise PermissionDenied("You are not assigned to this paper.")
    return paper


def _analysis(request, pk):
    analysis = get_object_or_404(
        StudyAnalysis.objects.select_related("paper__component", "subject", "student"),
        pk=pk,
        school=school_of(request),
        paper__isnull=False,
    )
    if not can_mark_paper(request.user, analysis.paper):
        raise PermissionDenied("You are not assigned to this paper.")
    return analysis


def _batch(request, pk):
    batch = get_object_or_404(
        AnalysisBatch.objects.select_related("paper__component", "paper__subject"),
        pk=pk,
        school=school_of(request),
    )
    if not can_mark_paper(request.user, batch.paper):
        raise PermissionDenied("You are not assigned to this paper.")
    return batch


def _roll_numbers(paper):
    """{student_id: roll number} for the paper's section."""
    return {e.student_id: e.roll_number for e in eligible_enrolments(paper)}


def _item(analysis, rolls):
    return {
        "id": analysis.pk,
        "student": analysis.student.full_name,
        "roll_no": rolls.get(analysis.student_id),
        "status": analysis.status,
        "step": analysis.step,
        "error": analysis.error,
    }


def _batch_row(batch):
    return {
        "id": batch.pk,
        "status": batch.status,
        "total": batch.total,
        "done": batch.done,
        "failed": batch.failed,
        "created_at": batch.created_at,
    }


def _batch_detail(batch):
    rolls = _roll_numbers(batch.paper)
    analyses = batch.analyses.select_related("student")
    items = sorted((_item(a, rolls) for a in analyses), key=lambda i: i["roll_no"] or 0)
    return {**_batch_row(batch), "paper_id": batch.paper_id, "items": items}


def _sheet_rolls(request, sheets):
    """The roll number for each sheet: given in order, else the file's name."""
    given = request.data.getlist("roll_numbers")
    if given and len(given) != len(sheets):
        raise ValidationError({"roll_numbers": ["Give one roll number for every answer sheet."]})
    raw = given or [Path(sheet.name).stem for sheet in sheets]
    return [int(value) if re.fullmatch(r"\d{1,9}", value.strip()) else None for value in raw]


class PaperBatchView(APIView):
    permission_classes = [IsTeacher]
    parser_classes = [MultiPartParser]

    def get_throttles(self):
        self.throttle_scope = "uploads" if self.request.method == "POST" else None
        return super().get_throttles()

    def get(self, request, pk):
        paper = _paper(request, pk)
        config = load_settings(school_of(request))
        roster = [
            {"roll_no": e.roll_number, "name": e.student.full_name} for e in eligible_enrolments(paper)
        ]
        return Response(
            {
                "results": [_batch_row(b) for b in paper.analysis_batches.all()[:50]],
                "unavailable": providers.unavailable_reason(config),
                "roster": roster,
                "max_file_mb": config["analysis.max_file_mb"],
            }
        )

    def post(self, request, pk):
        paper = _paper(request, pk)
        if paper.component.part != "internal":
            raise ValidationError(
                {"detail": "AI analysis is for midterm papers, so students can still improve."}
            )
        school = school_of(request)
        config = load_settings(school)
        reason = providers.unavailable_reason(config)
        if reason:
            raise Unavailable(reason)

        question = request.FILES.getlist("question_paper")
        sheets = request.FILES.getlist("answer_sheets")
        if len(question) != 1:
            raise ValidationError({"question_paper": ["Attach exactly one question paper."]})
        if not sheets:
            raise ValidationError({"answer_sheets": ["Attach at least one answer sheet."]})

        roster = {e.roll_number: e.student for e in eligible_enrolments(paper)}
        rolls = _sheet_rolls(request, sheets)
        errors, checked, seen = [], [], set()
        max_mb = config["analysis.max_file_mb"]
        try:
            paper_file = files.inspect(question[0], "question_paper", max_mb)
        except files.UploadRejected as exc:
            raise ValidationError({exc.field: [str(exc)]}) from None
        for row, (sheet, roll) in enumerate(zip(sheets, rolls), start=1):
            name = Path(sheet.name).name
            problem = None
            if roll not in roster:
                problem = f"{name}: no student in this paper's section has that roll number."
            elif roll in seen:
                problem = f"{name}: roll number {roll} appears twice."
            else:
                seen.add(roll)
                try:
                    item = files.inspect(sheet, "answer_sheets", max_mb)
                except files.UploadRejected as exc:
                    problem = str(exc)
                else:
                    if paper_file.pages + item.pages > config["analysis.max_pages"]:
                        problem = f"{name}: more than {config['analysis.max_pages']} pages with the question paper."
                    else:
                        checked.append((roster[roll], item))
            if problem:
                errors.append({"row": row, "column": name, "message": problem})
        if errors:
            return Response({"errors": errors}, status=400)

        with transaction.atomic():
            # Serialise this teacher's uploads so two cannot both pass the cap.
            type(request.teacher).objects.select_for_update().get(pk=request.teacher.pk)
            start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
            today = AnalysisBatch.objects.filter(teacher=request.teacher, created_at__gte=start).count()
            if today >= config["analysis.daily_cap_per_teacher"]:
                raise DailyCapReached
            batch = AnalysisBatch.objects.create(
                school=school, paper=paper, teacher=request.teacher, total=len(checked)
            )
            StudyUpload.objects.create(
                school=school, batch=batch, kind=StudyUpload.Kind.QUESTION_PAPER,
                stored_path=files.store(f"batch-{batch.pk}", paper_file), original_name=paper_file.name,
                mime=paper_file.mime, size_bytes=len(paper_file.data), pages=paper_file.pages,
            )
            queued = []
            for student, item in checked:
                analysis = StudyAnalysis.objects.create(
                    school=school, student=student, subject=paper.subject, paper=paper, batch=batch,
                    created_by_teacher=request.teacher, provider=config["ai.provider"],
                    model=config["ai.model"],
                )
                StudyUpload.objects.create(
                    school=school, analysis=analysis, kind=StudyUpload.Kind.ANSWER_SHEET,
                    stored_path=files.store(analysis.pk, item), original_name=item.name,
                    mime=item.mime, size_bytes=len(item.data), pages=item.pages,
                )
                pipeline.audit(analysis, Status.QUEUED, request.user)
                queued.append(analysis.pk)
        for analysis_id in queued:
            runner.start(analysis_id)
        batch.refresh_from_db()
        return Response(_batch_detail(batch), status=202)


class BatchDetailView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        return Response(_batch_detail(_batch(request, pk)))


class BatchCancelView(APIView):
    permission_classes = [IsTeacher]

    def post(self, request, pk):
        batch = _batch(request, pk)
        open_ones = batch.analyses.filter(status__in=[Status.QUEUED, Status.RUNNING])
        if not open_ones.exists():
            return Response({"detail": "This batch has already finished."}, status=409)
        open_ones.update(cancel_requested=True)
        AnalysisBatch.objects.filter(pk=batch.pk).update(status=AnalysisBatch.Status.CANCELLED)
        # Queued runs have not started, so they can be closed at once.
        for analysis in batch.analyses.filter(status=Status.QUEUED):
            StudyAnalysis.objects.filter(pk=analysis.pk, status=Status.QUEUED).update(
                status=Status.CANCELLED, finished_at=timezone.now()
            )
            files.delete_files(analysis.uploads.all())
        pipeline.refresh_batch(batch.pk)
        batch.refresh_from_db()
        return Response(_batch_detail(batch))


class BatchReleaseView(APIView):
    permission_classes = [IsTeacher]

    def post(self, request, pk):
        batch = _batch(request, pk)
        count = release.release(list(batch.analyses.filter(status=Status.DONE)), request.teacher)
        return Response({"released": count})


def _review_payload(analysis):
    return {
        **_item(analysis, _roll_numbers(analysis.paper)),
        "batch_id": analysis.batch_id,
        "teacher_note": analysis.teacher_note,
        "edited": analysis.edited,
        "released_at": analysis.released_at,
        "result_json": analysis.result_json,
        "steps": StepSerializer(analysis.steps.all(), many=True).data,
    }


class AreaSerializer(serializers.Serializer):
    topic = serializers.CharField(max_length=120)
    why = serializers.CharField(max_length=600, allow_blank=True)
    what_to_practice = serializers.CharField(max_length=600, allow_blank=True)
    priority = serializers.IntegerField(min_value=1, max_value=50)
    repeated = serializers.BooleanField(required=False, default=False)


class ReviewSerializer(serializers.Serializer):
    improvement_areas = AreaSerializer(many=True, required=False, max_length=20)
    teacher_note = serializers.CharField(max_length=500, required=False, allow_blank=True)


class AnalysisReviewView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, pk):
        return Response(_review_payload(_analysis(request, pk)))

    def patch(self, request, pk):
        analysis = _analysis(request, pk)
        if analysis.status != Status.DONE:
            return Response({"detail": "Only finished, unreleased feedback can be edited."}, status=409)
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "improvement_areas" in data:
            areas = [dict(a) for a in data["improvement_areas"]]
            if areas != analysis.result_json["improvement_areas"]:
                analysis.result_json = {**analysis.result_json, "improvement_areas": areas}
                analysis.edited = True
        if "teacher_note" in data:
            analysis.teacher_note = data["teacher_note"]
        analysis.save(update_fields=["result_json", "edited", "teacher_note", "updated_at"])
        return Response(_review_payload(analysis))


class AnalysisReleaseView(APIView):
    permission_classes = [IsTeacher]

    def post(self, request, pk):
        analysis = _analysis(request, pk)
        if not release.release([analysis], request.teacher):
            return Response({"detail": "Only finished feedback can be released, once."}, status=409)
        analysis.refresh_from_db()
        return Response(_review_payload(analysis))


class PaperSummaryView(APIView):
    """How many students in the class were weak in each topic."""

    permission_classes = [IsTeacher]

    def get(self, request, pk):
        paper = _paper(request, pk)
        latest = {}  # a re-run replaces the student's earlier reading
        for analysis in StudyAnalysis.objects.filter(
            paper=paper, status__in=[Status.DONE, Status.RELEASED]
        ).order_by("created_at", "id"):
            latest[analysis.student_id] = analysis
        students = defaultdict(set)
        names = {}
        for student_id, analysis in latest.items():
            for area in analysis.result_json["improvement_areas"]:
                key = pipeline.norm(area["topic"])
                names.setdefault(key, area["topic"].strip())
                students[key].add(student_id)
        topics = sorted(
            ({"topic": names[k], "students": len(v)} for k, v in students.items()),
            key=lambda t: (-t["students"], t["topic"]),
        )
        return Response({"analysed": len(latest), "topics": topics[:20]})


# --- Student: read only ------------------------------------------------------


def _released(request):
    return StudyAnalysis.objects.filter(
        school=school_of(request), student=request.student, status=Status.RELEASED
    ).select_related("subject", "paper__component")


def _feedback_row(analysis):
    return {
        "id": analysis.pk,
        "subject": analysis.subject_id,
        "subject_name": analysis.subject.name,
        "exam_name": analysis.paper.component.name if analysis.paper else "",
        "released_at": analysis.released_at,
    }


class MyFeedbackListView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        rows = _released(request).order_by("-released_at", "-id")[:100]
        return Response({"results": [_feedback_row(a) for a in rows]})


class MyFeedbackDetailView(APIView):
    permission_classes = [IsStudent]

    def get(self, request, pk):
        analysis = get_object_or_404(_released(request), pk=pk)
        return Response(
            {
                **_feedback_row(analysis),
                "result_json": analysis.result_json,
                "teacher_note": analysis.teacher_note,
                "edited": analysis.edited,
            }
        )


class WeaknessListView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        rows = StudentWeakness.objects.filter(
            school=school_of(request), student=request.student
        ).select_related("subject")
        subject = request.query_params.get("subject")
        if subject:
            if not subject.isdigit():
                raise ValidationError({"subject": ["Must be a subject id."]})
            rows = rows.filter(subject_id=int(subject))
        return Response({"results": WeaknessSerializer(rows[:100], many=True).data})
