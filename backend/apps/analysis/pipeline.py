"""Question paper + answer sheet -> a structured list of what to improve.

Stages: render, extract_questions, extract_answers, evaluate, aggregate. Each
writes a ``StudyAnalysisStep`` row. Before every model call the run checks for
cancellation, its time limit and its call limit.

Privacy: prompts carry the subject name, the documents and what the teacher typed,
never the student's name, roll number or department. Nothing here writes marks or
results.
"""

import json
import logging
import re
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep

from django.db import transaction
from django.utils import timezone
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import ValidationError

from apps.audit.models import AuditLog
from apps.core.settings_registry import load_settings

from . import files, ocr, render
from .llm import provider as providers
from .models import AnalysisBatch, StudentWeakness, StudyAnalysis, StudyAnalysisStep, StudyUpload
from .schemas import AggregateOut, AnswersOut, EvaluationOut, QuestionsOut

logger = logging.getLogger(__name__)

TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "llm" / "prompts"),
    undefined=StrictUndefined,
    autoescape=False,  # plain-text prompts, not HTML
)
ATTEMPTS = 3  # the first try plus two retries
# A free AI plan allows only so much a minute, so a batch has to wait its turn. A
# longer wait than this means the day's allowance is gone.
MAX_RATE_WAIT = 120
MAX_TOTAL_WAIT = 900
MAX_TEXT = 20000
OCR_SIDE = 2500  # Tesseract needs larger pages than a vision model
ESTIMATE_NOTICE = "Marks are estimates, not the teacher's marks."


class Cancelled(Exception):
    pass


class Gone(Exception):
    """The analysis was deleted while it was running."""


class Failed(Exception):
    """A message that is safe to show to the user."""


class Run:
    def __init__(self, analysis, config):
        self.analysis = analysis
        self.config = config
        self.deadline = monotonic() + config["analysis.run_timeout_s"]
        self.calls = 0
        self.seq = 0
        self.waited = 0
        self.provider = None
        self.system = TEMPLATES.get_template("system.j2").render(
            subject=analysis.subject.name, ocr=config["ai.ocr"]
        )

    def update(self, **values):
        """Writes by query, so a deleted row is never recreated."""
        values["updated_at"] = timezone.now()
        if not StudyAnalysis.objects.filter(pk=self.analysis.pk).update(**values):
            raise Gone

    def check(self):
        row = StudyAnalysis.objects.filter(pk=self.analysis.pk).values("cancel_requested").first()
        if row is None:
            raise Gone
        if row["cancel_requested"]:
            raise Cancelled
        if monotonic() >= self.deadline:
            raise Failed("The analysis ran out of time.")

    @contextmanager
    def step(self, name):
        self.check()
        self.seq += 1
        self.update(step=name)
        row = StudyAnalysisStep.objects.create(
            school_id=self.analysis.school_id, analysis_id=self.analysis.pk, seq=self.seq, name=name
        )
        detail = {}
        try:
            yield detail
        except BaseException:
            StudyAnalysisStep.objects.filter(pk=row.pk).update(
                status=StudyAnalysisStep.Status.FAILED, detail=detail or None, finished_at=timezone.now()
            )
            raise
        StudyAnalysisStep.objects.filter(pk=row.pk).update(
            status=StudyAnalysisStep.Status.DONE, detail=detail or None, finished_at=timezone.now()
        )

    def pause(self, seconds):
        """Sits out a rate limit. The wait does not count against the time limit."""
        self.waited += seconds
        self.deadline += seconds
        until = monotonic() + seconds
        while (left := until - monotonic()) > 0:
            self.check()
            sleep(min(2, left))

    def send(self, user, images, schema):
        while True:
            self.check()
            try:
                return self.provider.generate_json(
                    self.system,
                    user,
                    images,
                    schema.model_json_schema(),
                    timeout=max(1, min(120, self.deadline - monotonic())),
                )
            except providers.RateLimited as exc:
                if exc.wait > MAX_RATE_WAIT or self.waited + exc.wait > MAX_TOTAL_WAIT:
                    raise
                self.pause(exc.wait)

    def ask(self, template, schema, images=(), **context):
        """One validated reply, retrying twice with the error appended."""
        prompt = TEMPLATES.get_template(template).render(**context)
        error = ""
        for _ in range(ATTEMPTS):
            self.check()
            if self.calls >= self.config["analysis.max_llm_calls"]:
                raise Failed("The analysis reached its limit of model calls.")
            self.calls += 1
            self.update(llm_calls=self.calls)
            user = prompt
            if error:
                user += f"\n\nYour previous reply was rejected: {error}\nReply again with valid JSON only."
            try:
                reply = self.send(user, list(images), schema)
                return schema.model_validate(reply)
            except providers.BadJSON as exc:
                error = str(exc)
            except ValidationError as exc:
                error = "; ".join(
                    f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5]
                )
        raise Failed(f"The model's reply was not usable after {ATTEMPTS} tries: {error}"[:300])


def norm(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def _question_key(number):
    return re.sub(r"[^a-z0-9]", "", number.lower().removeprefix("q"))


def read_file(data, mime, use_ocr, check=lambda: None):
    """The page images of one file and the text read from it."""
    images, text = render.to_images(data, mime, max_side=OCR_SIDE if use_ocr else render.MAX_SIDE)
    # With OCR every page is read from its image: a scanner's watermark can give a
    # PDF a text layer that holds none of the writing.
    if use_ocr:
        read = []
        for _, image in images:
            check()
            read.append(ocr.read(image))
        text = "\n\n".join(part for part in read if part)
    return images, (text or "")[:MAX_TEXT]


def _load_pages(run, detail):
    pages = {"question_paper": ([], []), "answer_sheet": ([], [])}
    shared = run.analysis.batch.uploads.all() if run.analysis.batch_id else []
    use_ocr = run.config["ai.ocr"]
    for upload in [*shared, *run.analysis.uploads.order_by("kind", "sequence")]:
        if upload.text_reviewed:
            # The teacher's text stands in for the file.
            images, text = [], upload.extracted_text
        else:
            images, text = read_file(files.read(upload), upload.mime, use_ocr, run.check)
            StudyUpload.objects.filter(pk=upload.pk).update(extracted_text=text)
        pages[upload.kind][0].extend(images)
        if text:
            pages[upload.kind][1].append(text)
    for kind, (images, _) in pages.items():
        detail[f"{kind}_pages"] = len(images)
    if use_ocr:
        for kind, (images, text) in pages.items():
            found = "".join(text)
            detail[f"{kind}_ocr_chars"] = len(found)
            if not found:
                label = kind.replace("_", " ")
                raise Failed(f"OCR could not read any text in the {label}. Upload a clearer scan.")
            images.clear()
    return {k: (images, "\n\n".join(text)[:MAX_TEXT]) for k, (images, text) in pages.items()}


def _merge(questions, evaluations):
    """One row per extracted question, in paper order, whatever the model returned."""
    by_key = {_question_key(e.no): e for e in evaluations}
    rows = []
    for q in questions:
        evaluation = by_key.get(_question_key(q.no))
        if evaluation is None:
            rows.append(
                {"no": q.no, "topic": q.topic, "max_marks": q.max_marks, "est_marks": None,
                 "verdict": "unanswered", "issue": "This question could not be assessed.", "fix": "",
                 "unsure": True}
            )
            continue
        estimate = evaluation.est_marks
        if estimate is not None and q.max_marks is not None:
            estimate = min(estimate, q.max_marks)
        if estimate is None and evaluation.verdict == "unanswered":
            estimate = 0
        rows.append(
            {"no": q.no, "topic": q.topic, "max_marks": q.max_marks, "est_marks": estimate,
             "verdict": evaluation.verdict, "issue": evaluation.issue, "fix": evaluation.fix,
             "unsure": evaluation.unsure or estimate is None}
        )
    return rows


def _execute(run):
    analysis = run.analysis
    with run.step("render") as detail:
        pages = _load_pages(run, detail)

    with run.step("extract_questions") as detail:
        images, text = pages["question_paper"]
        questions = run.ask("extract_questions.j2", QuestionsOut, images, text=text).questions
        detail["questions"] = len(questions)

    with run.step("extract_answers") as detail:
        images, text = pages["answer_sheet"]
        answers = run.ask(
            "extract_answers.j2", AnswersOut, images, text=text, numbers=[q.no for q in questions]
        ).answers
        detail["answered"] = sum(a.answered for a in answers)

    with run.step("evaluate") as detail:
        by_key = {_question_key(a.no): a for a in answers}
        items = []
        for q in questions:
            answer = by_key.get(_question_key(q.no))
            items.append(
                {"no": q.no, "topic": q.topic, "question": q.text, "max_marks": q.max_marks,
                 "answered": bool(answer and answer.answered),
                 "answer": answer.answer_text if answer else ""}
            )
        batch = analysis.batch
        evaluations = run.ask(
            "evaluate.j2", EvaluationOut, items=json.dumps(items, ensure_ascii=False),
            syllabus=batch.syllabus if batch else "",
            instructions=batch.instructions if batch else "",
        ).questions
        rows = _merge(questions, evaluations)
        detail["evaluated"] = len(rows)

    # What was read, so the teacher can check each mark against it.
    read = [{**row, "question": item["question"], "answer": item["answer"]} for row, item in zip(rows, items)]
    if batch and batch.kind == AnalysisBatch.Kind.MARKING:
        # Marks only: no advice is written, so that call is not made.
        return {"questions": read, "improvement_areas": []}

    with run.step("aggregate") as detail:
        past = list(
            StudentWeakness.objects.filter(
                student_id=analysis.student_id, subject_id=analysis.subject_id
            ).order_by("-times_seen", "topic")[:20]
        )
        aggregate = run.ask(
            "aggregate.j2", AggregateOut,
            items=json.dumps(rows, ensure_ascii=False),
            past=[{"topic": w.topic, "times_seen": w.times_seen} for w in past],
        )
        # "Seen before" is a fact from our table, so the model's flag is ignored.
        seen = {norm(w.topic) for w in past}
        areas = sorted(aggregate.improvement_areas, key=lambda a: a.priority)
        for area in areas:
            area.repeated = norm(area.topic) in seen
        limitations = [x for x in aggregate.limitations if x != ESTIMATE_NOTICE]
        result = {
            "summary": aggregate.summary,
            # The rows above leave the answers out, to keep the last prompt small.
            "questions": read,
            "went_well": [p.model_dump() for p in aggregate.went_well],
            "gaps": [g.model_dump() for g in aggregate.gaps],
            "topics": [t.model_dump() for t in aggregate.topics],
            "improvement_areas": [a.model_dump() for a in areas],
            "confidence": aggregate.confidence,
            "limitations": [ESTIMATE_NOTICE, *limitations],
        }
        detail["improvement_areas"] = len(areas)
    return result


@transaction.atomic
def _save(run, result):
    run.check()
    run.update(
        status=StudyAnalysis.Status.DONE, step="", result_json=result, finished_at=timezone.now()
    )


def refresh_batch(batch_id):
    """Recounts a batch and, once nothing is pending, drops its question paper."""
    if batch_id is None:
        return
    batch = AnalysisBatch.objects.select_related("school").filter(pk=batch_id).first()
    if batch is None:
        return
    statuses = list(batch.analyses.values_list("status", flat=True))
    batch.done = sum(s in (StudyAnalysis.Status.DONE, StudyAnalysis.Status.RELEASED) for s in statuses)
    batch.failed = statuses.count(StudyAnalysis.Status.FAILED)
    pending = StudyAnalysis.Status.QUEUED in statuses or StudyAnalysis.Status.RUNNING in statuses
    if not pending and batch.status == AnalysisBatch.Status.RUNNING:
        batch.status = AnalysisBatch.Status.DONE
    batch.save(update_fields=["done", "failed", "status", "updated_at"])
    if not pending and not keep_files(load_settings(batch.school)):
        files.delete_files(batch.uploads.all())


def keep_files(config):
    """Copy view needs the scanned sheets, so enabling it keeps them."""
    return config["analysis.keep_files"] or config["copy_view.enabled"]


def audit(analysis, status, actor=None):
    """Who ran what with which model. Never the content."""
    AuditLog.objects.create(
        school_id=analysis.school_id,
        actor=actor,
        action=AuditLog.Action.ANALYSIS_RUN,
        summary=f"Study analysis {analysis.pk}: {status}",
        target_model="analysis.StudyAnalysis",
        target_id=str(analysis.pk),
        after={
            "student_id": analysis.student_id,
            "subject_id": analysis.subject_id,
            "provider": analysis.provider,
            "model": analysis.model,
            "status": status,
        },
    )


def run_analysis(analysis_id):
    analysis = (
        StudyAnalysis.objects.select_related("school", "subject", "created_by_teacher__user")
        .filter(pk=analysis_id, status=StudyAnalysis.Status.QUEUED)
        .first()
    )
    if analysis is None:
        return
    config = load_settings(analysis.school)
    run = Run(analysis, config)
    status, error = StudyAnalysis.Status.DONE, ""
    try:
        run.update(status=StudyAnalysis.Status.RUNNING, started_at=timezone.now())
        run.provider = providers.get_provider(config)
        _save(run, _execute(run))
    except Gone:
        return
    except Cancelled:
        status = StudyAnalysis.Status.CANCELLED
    except (Failed, ocr.OCRError, providers.ProviderError, providers.BadJSON) as exc:
        status, error = StudyAnalysis.Status.FAILED, str(exc)[:300]
    except Exception:
        logger.exception("Study analysis %s crashed", analysis_id)
        status, error = StudyAnalysis.Status.FAILED, "Something went wrong while reading the files."
    finally:
        if not keep_files(config):
            files.delete_files(analysis.uploads.all())

    if status != StudyAnalysis.Status.DONE:
        StudyAnalysis.objects.filter(pk=analysis_id).update(
            status=status, error=error, finished_at=timezone.now(), updated_at=timezone.now()
        )
    refresh_batch(analysis.batch_id)
    teacher = analysis.created_by_teacher
    audit(analysis, status, teacher.user if teacher else None)
