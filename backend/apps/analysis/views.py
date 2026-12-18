"""Study analysis endpoints.

A teacher uploads one question paper and a sheet per student for a paper they
mark, reviews what the model made of it, approves the marks and releases the
feedback. Students only read their own released feedback; they upload nothing.
"""

import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsStudent, IsTeacher, can_mark_paper
from apps.audit.models import AuditLog
from apps.core.settings_registry import load_settings
from apps.core.tenancy import school_of
from apps.exams.models import Exam, MarkEntry
from apps.exams.services import marks as marks_service
from apps.exams.services.marks import eligible_enrolments

from . import files, ocr, pipeline, release, runner
from .llm import provider as providers
from .models import AnalysisBatch, StudentWeakness, StudyAnalysis, StudyUpload
from .serializers import StepSerializer, WeaknessSerializer

Status = StudyAnalysis.Status
MAX_SYLLABUS, MAX_INSTRUCTIONS = 4000, 2000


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
        "marks_approved": analysis.marks_approved,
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


def _last_brief(teacher, paper):
    """What this teacher told the model last time for this subject, to start from."""
    batch = (
        AnalysisBatch.objects.filter(
            teacher=teacher, paper__subject=paper.subject_id, kind=AnalysisBatch.Kind.MARKING
        )
        .exclude(syllabus="", instructions="")
        .order_by("-created_at", "-id")
        .first()
    )
    return {
        "syllabus": batch.syllabus if batch else "",
        "instructions": batch.instructions if batch else "",
    }


def _brief(request):
    brief = {}
    for field, limit in (("syllabus", MAX_SYLLABUS), ("instructions", MAX_INSTRUCTIONS)):
        text = str(request.data.get(field, "")).replace("\r\n", "\n").strip()
        if len(text) > limit:
            raise ValidationError({field: [f"Keep this under {limit} characters."]})
        brief[field] = text
    return brief


def _kind(value):
    if not value:
        return AnalysisBatch.Kind.FEEDBACK
    if value not in AnalysisBatch.Kind.values:
        raise ValidationError({"kind": ["Must be feedback or marking."]})
    return value


def _is_marking(analysis):
    return analysis.batch is not None and analysis.batch.kind == AnalysisBatch.Kind.MARKING


def _given_text(value):
    text = str(value).replace("\r\n", "\n").strip()
    if len(text) > pipeline.MAX_TEXT:
        raise ValidationError({"detail": f"Keep each text under {pipeline.MAX_TEXT} characters."})
    return {"extracted_text": text, "text_reviewed": True} if text else {}


class ExtractTextView(APIView):
    """Reads the text of files before they are sent to be checked. Stores nothing."""

    permission_classes = [IsTeacher]
    parser_classes = [MultiPartParser]
    throttle_scope = "uploads"

    def post(self, request, pk):
        paper = _paper(request, pk)
        config = load_settings(school_of(request))
        chosen = request.FILES.getlist("files")
        if not chosen:
            raise ValidationError({"detail": "Attach at least one file."})
        if len(chosen) > len(eligible_enrolments(paper)) + 1:
            raise ValidationError({"detail": "That is more files than this section has students."})

        results = []
        for upload in chosen:
            name = Path(upload.name).name
            try:
                item = files.inspect(upload, "answer_sheets", config["analysis.max_file_mb"])
                if item.pages > config["analysis.max_pages"]:
                    raise files.UploadRejected(
                        "answer_sheets", f"{name}: more than {config['analysis.max_pages']} pages."
                    )
                _, text = pipeline.read_file(item.data, item.mime, config["ai.ocr"])
            except files.UploadRejected as exc:
                raise ValidationError({"detail": str(exc)}) from None
            except ocr.OCRError as exc:
                raise Unavailable(str(exc)) from None
            results.append({"name": name, "text": text})
        return Response({"results": results})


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
                "results": [
                    _batch_row(b)
                    for b in paper.analysis_batches.filter(kind=_kind(request.query_params.get("kind")))[:50]
                ],
                "unavailable": providers.unavailable_reason(config),
                "roster": roster,
                "max_file_mb": config["analysis.max_file_mb"],
                "last": _last_brief(request.teacher, paper),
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

        kind = _kind(request.data.get("kind"))
        brief = _brief(request) if kind == AnalysisBatch.Kind.MARKING else {}
        roster = {e.roll_number: e.student for e in eligible_enrolments(paper)}
        rolls = _sheet_rolls(request, sheets)
        texts = request.data.getlist("sheet_texts")
        if texts and len(texts) != len(sheets):
            raise ValidationError({"sheet_texts": ["Give one text for every answer sheet."]})
        paper_text = _given_text(request.data.get("question_text", ""))
        sheet_texts = [_given_text(text) for text in texts] or [{}] * len(sheets)
        errors, checked, seen = [], [], set()
        max_mb = config["analysis.max_file_mb"]
        try:
            paper_file = files.inspect(question[0], "question_paper", max_mb)
        except files.UploadRejected as exc:
            raise ValidationError({exc.field: [str(exc)]}) from None
        for row, (sheet, roll, given) in enumerate(zip(sheets, rolls, sheet_texts), start=1):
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
                        checked.append((roster[roll], item, given))
            if problem:
                errors.append({"row": row, "column": name, "message": problem})
        if errors:
            return Response({"errors": errors}, status=400)

        with transaction.atomic():
            # Serialise this teacher's uploads so two cannot both pass the cap.
            type(request.teacher).objects.select_for_update().get(pk=request.teacher.pk)
            start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
            today = AnalysisBatch.objects.filter(
                teacher=request.teacher, created_at__gte=start, kind=kind
            ).count()
            if today >= config["analysis.daily_cap_per_teacher"]:
                raise DailyCapReached
            batch = AnalysisBatch.objects.create(
                school=school, paper=paper, teacher=request.teacher, total=len(checked), kind=kind, **brief
            )
            StudyUpload.objects.create(
                school=school, batch=batch, kind=StudyUpload.Kind.QUESTION_PAPER,
                stored_path=files.store(f"batch-{batch.pk}", paper_file), original_name=paper_file.name,
                mime=paper_file.mime, size_bytes=len(paper_file.data), pages=paper_file.pages, **paper_text,
            )
            queued = []
            for student, item, given in checked:
                analysis = StudyAnalysis.objects.create(
                    school=school, student=student, subject=paper.subject, paper=paper, batch=batch,
                    created_by_teacher=request.teacher, provider=config["ai.provider"],
                    model=config["ai.model"],
                )
                StudyUpload.objects.create(
                    school=school, analysis=analysis, kind=StudyUpload.Kind.ANSWER_SHEET,
                    stored_path=files.store(analysis.pk, item), original_name=item.name,
                    mime=item.mime, size_bytes=len(item.data), pages=item.pages, **given,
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


def _uploads(analysis):
    """The question paper the batch shared, then this student's sheet."""
    shared = list(analysis.batch.uploads.all()) if analysis.batch_id else []
    return [*shared, *analysis.uploads.order_by("sequence")]


def _file(analysis, kind):
    return next((u for u in _uploads(analysis) if u.kind == kind and u.stored_path), None)


def _current_mark(analysis):
    mark = MarkEntry.objects.filter(
        exam=analysis.paper_id, enrolment__student=analysis.student_id
    ).first()
    if mark is None:
        return None
    return "AB" if mark.is_absent else str(mark.marks_obtained)


def _review_payload(analysis):
    sheet = _file(analysis, StudyUpload.Kind.ANSWER_SHEET)
    return {
        **_item(analysis, _roll_numbers(analysis.paper)),
        "batch_id": analysis.batch_id,
        "teacher_note": analysis.teacher_note,
        "edited": analysis.edited,
        "released_at": analysis.released_at,
        "result_json": analysis.result_json,
        "steps": StepSerializer(analysis.steps.all(), many=True).data,
        "exam_name": analysis.paper.component.name,
        "exam_max": str(analysis.paper.component.max_marks),
        "current_mark": _current_mark(analysis),
        "sheet_mime": sheet.mime if sheet else None,
        "uploads": [
            {
                "kind": u.kind,
                "name": u.original_name,
                "mime": u.mime if u.stored_path else None,
                "text": u.extracted_text,
                "reviewed": u.text_reviewed,
            }
            for u in _uploads(analysis)
        ],
        "syllabus": analysis.batch.syllabus if analysis.batch_id else "",
        "instructions": analysis.batch.instructions if analysis.batch_id else "",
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
        if analysis.status != Status.DONE or _is_marking(analysis):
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


@method_decorator(xframe_options_sameorigin, name="dispatch")
class AnalysisSheetView(APIView):
    """What the teacher uploaded: the student's sheet, or ``?kind=question_paper``."""

    permission_classes = [IsTeacher]

    def get(self, request, pk):
        kind = request.query_params.get("kind") or StudyUpload.Kind.ANSWER_SHEET
        sheet = _file(_analysis(request, pk), kind)
        if sheet is None:
            return Response({"detail": "This file is no longer stored."}, status=404)
        response = HttpResponse(files.read(sheet), content_type=sheet.mime)
        response["Content-Disposition"] = "inline"
        response["Cache-Control"] = "private, no-store"
        return response


class ApproveMarksSerializer(serializers.Serializer):
    # One per question, in the order the analysis lists them.
    marks = serializers.ListField(child=serializers.CharField(max_length=10), min_length=1, max_length=100)
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)


class AnalysisMarksView(APIView):
    """The teacher's marks for each question; their total goes into the register.

    The model only suggests. What is saved is what the teacher sends, through the
    same rules as marks typed by hand.
    """

    permission_classes = [IsTeacher]

    def post(self, request, pk):
        analysis = _analysis(request, pk)
        if analysis.status != Status.DONE or not _is_marking(analysis):
            return Response({"detail": "Only a checked copy can have its marks approved."}, status=409)
        serializer = ApproveMarksSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        questions = analysis.result_json["questions"]
        if len(data["marks"]) != len(questions):
            raise ValidationError({"detail": f"Give marks for all {len(questions)} questions."})

        exam_max = analysis.paper.component.max_marks
        awarded = []
        for question, value in zip(questions, data["marks"]):
            limit = exam_max if question["max_marks"] is None else Decimal(str(question["max_marks"]))
            try:
                awarded.append(marks_service.parse_marks(value, limit))
            except ValueError as exc:
                raise ValidationError({"detail": f"Question {question['no']}: {exc}"}) from None
        total = sum(awarded)
        if total > exam_max:
            raise ValidationError(
                {"detail": f"The questions add to {total.normalize():f}, but this exam is out of {exam_max.normalize():f}."}
            )

        row = {"student_id": analysis.student_id, "marks": str(total)}
        try:
            with transaction.atomic():
                marks_service.upsert_marks(request.user, analysis.paper, [row], data.get("reason"))
                analysis.result_json = {
                    **analysis.result_json,
                    "questions": [{**q, "awarded": float(a)} for q, a in zip(questions, awarded)],
                }
                analysis.marks_approved = total
                analysis.marks_approved_at = timezone.now()
                analysis.save(
                    update_fields=["result_json", "marks_approved", "marks_approved_at", "updated_at"]
                )
                _audit_approval(request.user, analysis, questions, total)
        except marks_service.MarksInvalid as exc:
            raise ValidationError({"detail": exc.errors[0]["message"]}) from None
        except marks_service.MarksLocked as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response(_review_payload(analysis))


def _audit_approval(user, analysis, questions, total):
    """How far the teacher's total is from what the model suggested."""
    suggested = [q["est_marks"] for q in questions]
    ai = "not complete" if None in suggested else f"{sum(suggested):g}"
    AuditLog.objects.create(
        school_id=analysis.school_id,
        actor=user,
        action=AuditLog.Action.MARKS_APPROVED,
        summary=(
            f"{analysis.student.full_name}, {analysis.subject.name} {analysis.paper.component.name}: "
            f"AI suggested {ai}, teacher approved {total.normalize():f}"
        )[:300],
        target_model="analysis.StudyAnalysis",
        target_id=str(analysis.pk),
        after={"student_id": analysis.student_id, "marks": str(total)},
    )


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
        ).exclude(batch__kind=AnalysisBatch.Kind.MARKING).order_by("created_at", "id"):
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
