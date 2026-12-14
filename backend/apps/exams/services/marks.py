"""The one way marks are written in the college model.

Single entry, bulk entry, update and Excel upload all end in
:func:`upsert_marks`, so they cannot disagree about who may write, what is
valid, or what gets recorded.
"""

from decimal import Decimal, InvalidOperation

from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from apps.accounts.permissions import can_mark_paper, teacher_of
from apps.audit.models import AuditLog
from apps.core.settings_registry import get_setting
from apps.reports.models import TermResult
from apps.schools.models import Enrolment

from ..models import Exam, MarkEntry, MarkRevision

REASON_MIN, REASON_MAX = 5, 200


class MarksInvalid(Exception):
    """One or more rows are unacceptable; nothing was saved."""

    def __init__(self, errors):
        super().__init__("Some rows are not valid. Nothing was saved.")
        self.errors = errors


class MarksLocked(Exception):
    pass


def eligible_enrolments(paper):
    """Active students of the paper's section, in the subject's department."""
    enrolments = Enrolment.objects.filter(
        school=paper.school_id,
        academic_year=paper.academic_year_id,
        section=paper.section_id,
        status=Enrolment.Status.ACTIVE,
    ).select_related("student")
    if paper.subject.department_id:
        enrolments = enrolments.filter(student__department=paper.subject.department_id)
    return enrolments.order_by("roll_number")


def parse_marks(value, maximum):
    """A Decimal within 0..maximum with at most 2 decimals, or ValueError."""
    message = f"Marks must be a number from 0 to {maximum.normalize():f} with at most 2 decimals."
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        raise ValueError("Marks are required.")
    try:
        number = Decimal(str(value).strip())
        if not number.is_finite() or number < 0 or number > maximum:
            raise ValueError(message)
        rounded = number.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(message) from None
    if number != rounded:
        raise ValueError(message)
    return rounded


def clean_reason(reason):
    """The stripped reason if it is 5 to 200 characters long, else None."""
    if not isinstance(reason, str):
        return None
    text = reason.strip()
    return text if REASON_MIN <= len(text) <= REASON_MAX else None


@transaction.atomic
def upsert_marks(teacher, paper, rows, reason=None, *, as_exam_cell=False, correcting_published=False):
    """Creates or changes marks for ``paper``.

    ``rows`` is a list of ``{"student_id", "marks", "reason"?}``. Changing an
    existing value needs a reason (per row, or ``reason`` for all) and writes a
    revision. Every row is checked before anything is written.

    Returns a list of ``{"student_id", "mark_id", "marks", "action"}``.

    The last two arguments are for resolving a student's query: the exam cell
    need not teach the paper, and a published mark may be corrected.
    """
    cell = teacher_of(teacher) if as_exam_cell else None
    exam_cell = cell is not None and cell.is_exam_cell and cell.school_id == paper.school_id
    if not exam_cell and not can_mark_paper(teacher, paper):
        raise PermissionDenied("You are not assigned to this paper.")

    enrolments = {e.student_id: e for e in eligible_enrolments(paper)}
    existing = {
        m.enrolment_id: m
        for m in MarkEntry.objects.select_for_update().filter(school=paper.school_id, exam=paper)
    }
    maximum = paper.component.max_marks

    errors, planned, seen = [], [], set()

    def fail(index, student_id, message):
        errors.append({"row": index, "student_id": student_id, "message": message})

    for index, row in enumerate(rows):
        student_id = row.get("student_id") if isinstance(row, dict) else None
        if not isinstance(student_id, int) or student_id not in enrolments:
            fail(index, student_id, "This student is not in this paper's section.")
            continue
        if student_id in seen:
            fail(index, student_id, "This student appears more than once.")
            continue
        seen.add(student_id)
        try:
            value = parse_marks(row.get("marks"), maximum)
        except ValueError as exc:
            fail(index, student_id, str(exc))
            continue
        enrolment = enrolments[student_id]
        mark = existing.get(enrolment.id)
        why = None
        if mark is not None and mark.marks_obtained != value:
            why = clean_reason(row.get("reason") or reason)
            if why is None:
                current = "AB" if mark.is_absent else f"{mark.marks_obtained}"
                fail(
                    index,
                    student_id,
                    f"Already entered as {current}. Give a reason of {REASON_MIN} to "
                    f"{REASON_MAX} characters to change it.",
                )
                continue
        planned.append((enrolment, mark, value, why))
    if errors:
        raise MarksInvalid(errors)

    changed_ids = [e.id for e, mark, value, _ in planned if mark is None or mark.marks_obtained != value]
    results = TermResult.objects.filter(
        school=paper.school_id, term=paper.component.term_id, enrolment_id__in=changed_ids
    )
    locked = not correcting_published and not get_setting(paper.school, "marks.allow_edit_after_compute")
    if changed_ids and locked:
        if (
            paper.status == Exam.Status.PUBLISHED
            or results.filter(status=TermResult.Status.PUBLISHED).exists()
        ):
            raise MarksLocked("Results are published, so these marks can no longer be changed.")

    saved, inserted, updated, changes = [], 0, 0, []
    for enrolment, mark, value, why in planned:
        action = "unchanged"
        if mark is None:
            mark = MarkEntry.objects.create(
                school=paper.school, exam=paper, enrolment=enrolment,
                marks_obtained=value, uploaded_by=teacher,
            )
            action = "created"
            inserted += 1
            changes.append({"student": enrolment.student.full_name, "old": None, "new": str(value)})
        elif mark.marks_obtained != value:
            MarkRevision.objects.create(
                school=paper.school, mark=mark, old_marks=mark.marks_obtained,
                new_marks=value, changed_by=teacher, reason=why,
            )
            old = "AB" if mark.is_absent else str(mark.marks_obtained)
            changes.append(
                {"student": enrolment.student.full_name, "old": old, "new": str(value), "reason": why}
            )
            mark.marks_obtained = value
            mark.is_absent = False
            mark.uploaded_by = teacher
            mark.save(update_fields=["marks_obtained", "is_absent", "uploaded_by", "updated_at"])
            action = "updated"
            updated += 1
        saved.append(
            {"student_id": enrolment.student_id, "mark_id": mark.pk, "marks": str(value), "action": action}
        )

    if changed_ids:
        results.update(stale=True)
        if paper.status in (Exam.Status.SCHEDULED, Exam.Status.ATTENDANCE_RECORDED):
            paper.status = Exam.Status.MARKS_UPLOADED
            paper.save(update_fields=["status", "updated_at"])
        AuditLog.objects.create(
            school=paper.school,
            actor=teacher,
            action=AuditLog.Action.MARKS_CHANGED if updated else AuditLog.Action.MARKS_UPLOADED,
            summary=f"{inserted} added, {updated} changed: {paper}"[:300],
            target_model="exams.Exam",
            target_id=str(paper.pk),
            after={"changes": changes},
        )
    return saved
