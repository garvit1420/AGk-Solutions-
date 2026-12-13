"""Exam sheets: template download, upload, single-row corrections.

One sheet per exam carries both attendance and marks, because that is how a
teacher fills it in. Values are stored as written; anything suspicious (marks
above maximum, absent with marks) is left for the discrepancy engine to flag
rather than being silently corrected here.
"""

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.academics.models import TeacherAssignment
from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.ingestion.models import DataKind, UploadBatch
from apps.ingestion.sheets import build_workbook, find_column, read_rows
from apps.schools.models import Enrolment

from ..models import Exam, ExamAttendance, MarkEntry

Presence = ExamAttendance.Presence

_PRESENCE_WORDS = {
    "p": Presence.PRESENT,
    "present": Presence.PRESENT,
    "a": Presence.ABSENT,
    "ab": Presence.ABSENT,
    "absent": Presence.ABSENT,
    "e": Presence.EXEMPTED,
    "exempt": Presence.EXEMPTED,
    "exempted": Presence.EXEMPTED,
    "ne": Presence.NOT_ELIGIBLE,
    "noteligible": Presence.NOT_ELIGIBLE,
}
_ABSENT_MARK_WORDS = {"ab", "a", "absent"}
MAX_MARK_VALUE = Decimal("9999.99")

PRESENCE_CODE = {
    Presence.PRESENT: "P",
    Presence.ABSENT: "A",
    Presence.EXEMPTED: "E",
    Presence.NOT_ELIGIBLE: "NE",
}


class ExamLocked(Exception):
    """Results for this exam are published; its data can no longer change."""


def can_edit_exam(user, exam):
    if user.school_id != exam.school_id:
        return False
    if user.role in (Role.ADMIN, Role.PRINCIPAL):
        return True
    if user.role == Role.CLASS_TEACHER and exam.section.class_teacher_id == user.id:
        return True
    return TeacherAssignment.objects.filter(
        school=exam.school,
        academic_year=exam.academic_year,
        teacher=user,
        section=exam.section,
        subject=exam.subject,
    ).exists()


def section_enrolments(exam):
    return list(
        Enrolment.objects.filter(
            school=exam.school,
            academic_year=exam.academic_year,
            section=exam.section,
            status=Enrolment.Status.ACTIVE,
        )
        .select_related("student")
        .order_by("roll_number")
    )


def exam_sheet_rows(exam):
    """Every student in the section with their current attendance and marks."""
    attendance = {a.enrolment_id: a for a in exam.attendance_records.all()}
    marks = {m.enrolment_id: m for m in exam.mark_entries.all()}
    rows = []
    for enrolment in section_enrolments(exam):
        att = attendance.get(enrolment.id)
        mark = marks.get(enrolment.id)
        rows.append(
            {
                "enrolment_id": enrolment.id,
                "roll_number": enrolment.roll_number,
                "admission_number": enrolment.student.admission_number,
                "student_name": enrolment.student.full_name,
                "presence": att.presence if att else None,
                "is_absent": bool(mark and mark.is_absent),
                "marks_obtained": (
                    str(mark.marks_obtained) if mark and mark.marks_obtained is not None else None
                ),
                "has_mark_entry": mark is not None,
            }
        )
    return rows


def template_bytes(exam):
    max_marks = exam.component.max_marks.normalize()
    headers = ["Roll No", "Admission No", "Student Name", "Attendance (P/A/E)", f"Marks (max {max_marks})"]
    rows = []
    for row in exam_sheet_rows(exam):
        marks = "AB" if row["is_absent"] else row["marks_obtained"]
        if marks is not None and marks != "AB":
            marks = float(marks)
        rows.append(
            [
                row["roll_number"],
                row["admission_number"],
                row["student_name"],
                PRESENCE_CODE.get(row["presence"], ""),
                marks,
            ]
        )
    instructions = [
        f"{exam.subject.name} - {exam.component.name} - {exam.section}",
        "",
        "Attendance: P = present, A = absent, E = exempted.",
        f"Marks: a number from 0 to {max_marks}. Write AB for an absent student.",
        "Do not change Roll No or Admission No. Do not add or remove columns.",
        "Leave a row's marks empty only if you have not marked that copy yet.",
    ]
    return build_workbook(f"{exam.subject.code} {exam.section}", headers, rows, instructions)


@dataclass
class ParsedRow:
    row_number: int
    enrolment: Enrolment
    presence: str
    marks: Decimal | None
    marked_absent: bool


@dataclass
class UploadResult:
    rows_total: int = 0
    rows_imported: int = 0
    errors: list = field(default_factory=list)

    def error(self, row, column, message):
        self.errors.append({"row": row, "column": column, "message": message})


def parse_marks_cell(value):
    """Returns (marks, marked_absent). Raises ValueError with a readable reason."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, False
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _ABSENT_MARK_WORDS:
            return None, True
    else:
        text = str(value)
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"'{value}' is not a number or AB.") from None
    if not number.is_finite():
        raise ValueError(f"'{value}' is not a valid number.")
    if number != number.quantize(Decimal("0.01")):
        raise ValueError("Marks can have at most 2 decimal places.")
    if abs(number) > MAX_MARK_VALUE:
        raise ValueError(f"'{value}' is far too large to be a mark.")
    return number.quantize(Decimal("0.01")), False


def parse_presence_cell(value):
    if value is None or not str(value).strip():
        return None
    key = "".join(ch for ch in str(value).lower() if ch.isalpha())
    if key not in _PRESENCE_WORDS:
        raise ValueError(f"'{value}' is not P, A or E.")
    return _PRESENCE_WORDS[key]


def parse_exam_sheet(exam, uploaded_file):
    """Validates every row before anything is written. Returns (rows, result)."""
    result = UploadResult()
    headers, raw_rows = read_rows(uploaded_file)
    result.rows_total = len(raw_rows)

    roll_col = find_column(headers, "roll")
    admission_col = find_column(headers, "admission")
    presence_col = find_column(headers, "attendance", "presence")
    marks_col = find_column(headers, "marks")
    missing = [
        name
        for name, col in (("Roll No", roll_col), ("Attendance", presence_col), ("Marks", marks_col))
        if col is None
    ]
    if missing:
        result.error(1, ", ".join(missing), "Required column not found. Use the downloaded template.")
        return [], result

    by_roll = {e.roll_number: e for e in section_enrolments(exam)}
    seen = set()
    parsed = []
    for row_number, values in raw_rows:
        raw_roll = values.get(roll_col)
        try:
            roll = int(Decimal(str(raw_roll).strip()))
        except (InvalidOperation, ValueError):
            result.error(row_number, "Roll No", f"'{raw_roll}' is not a roll number.")
            continue
        enrolment = by_roll.get(roll)
        if enrolment is None:
            result.error(row_number, "Roll No", f"Roll {roll} is not in {exam.section}.")
            continue
        if roll in seen:
            result.error(row_number, "Roll No", f"Roll {roll} appears more than once.")
            continue
        seen.add(roll)

        if admission_col:
            admission = str(values.get(admission_col) or "").strip()
            if admission and admission != enrolment.student.admission_number:
                result.error(
                    row_number,
                    "Admission No",
                    f"Roll {roll} is {enrolment.student.admission_number} "
                    f"({enrolment.student.full_name}), not {admission}.",
                )
                continue

        try:
            marks, marked_absent = parse_marks_cell(values.get(marks_col))
        except ValueError as exc:
            result.error(row_number, "Marks", str(exc))
            continue
        try:
            presence = parse_presence_cell(values.get(presence_col))
        except ValueError as exc:
            result.error(row_number, "Attendance", str(exc))
            continue

        if presence is None:
            if marked_absent:
                presence = Presence.ABSENT
            elif marks is not None:
                presence = Presence.PRESENT
            else:
                continue  # an untouched row: nothing to record yet

        parsed.append(ParsedRow(row_number, enrolment, presence, marks, marked_absent))
    return parsed, result


def _ensure_unlocked(exam):
    if exam.status == Exam.Status.PUBLISHED:
        raise ExamLocked("Results for this exam are published and can no longer be changed.")


def _apply_row(exam, enrolment, presence, marks, marked_absent, user, batch=None):
    """Writes one student's attendance and marks. Returns (before, after) snapshots."""
    attendance = ExamAttendance.objects.filter(exam=exam, enrolment=enrolment).first()
    mark = MarkEntry.objects.filter(exam=exam, enrolment=enrolment).first()
    before = {
        "presence": attendance.presence if attendance else None,
        "marks": "AB" if mark and mark.is_absent else (str(mark.marks_obtained) if mark else None),
    }

    if attendance is None:
        ExamAttendance.objects.create(
            school=exam.school, exam=exam, enrolment=enrolment, presence=presence, recorded_by=user
        )
    elif attendance.presence != presence:
        attendance.presence = presence
        attendance.recorded_by = user
        attendance.save(update_fields=["presence", "recorded_by", "updated_at"])

    is_absent = marked_absent or (marks is None and presence != Presence.PRESENT)
    if marks is None and not is_absent:
        # Present with an empty marks cell: the copy has not been marked yet.
        if mark is not None:
            mark.delete()
    else:
        values = {
            "is_absent": is_absent,
            "marks_obtained": None if is_absent else marks,
            "uploaded_by": user,
            "upload_batch": batch,
        }
        if mark is None:
            MarkEntry.objects.create(school=exam.school, exam=exam, enrolment=enrolment, **values)
        else:
            for key, value in values.items():
                setattr(mark, key, value)
            mark.save()

    after = {
        "presence": presence,
        "marks": "AB" if is_absent else (str(marks) if marks is not None else None),
    }
    return before, after


def import_exam_sheet(exam, uploaded_file, user):
    """Parses and, if every row is valid, applies an uploaded sheet atomically.

    A sheet with any invalid row is rejected whole, so a half-applied upload
    can never leave the class in a mixed state.
    """
    _ensure_unlocked(exam)
    parsed, result = parse_exam_sheet(exam, uploaded_file)

    uploaded_file.seek(0)
    digest = hashlib.sha256(uploaded_file.read()).hexdigest()
    uploaded_file.seek(0)

    with transaction.atomic():
        batch = UploadBatch.objects.create(
            school=exam.school,
            data_kind=DataKind.MARKS,
            original_filename=uploaded_file.name[:255],
            stored_file=uploaded_file,
            file_sha256=digest,
            exam=exam,
            academic_year=exam.academic_year,
            uploaded_by=user,
            rows_total=result.rows_total,
            rows_rejected=len(result.errors),
            error_report=result.errors,
            status=UploadBatch.Status.FAILED if result.errors else UploadBatch.Status.PROCESSING,
        )
        if result.errors:
            return batch, result

        for row in parsed:
            _apply_row(exam, row.enrolment, row.presence, row.marks, row.marked_absent, user, batch)
        result.rows_imported = len(parsed)

        batch.rows_imported = result.rows_imported
        batch.status = UploadBatch.Status.COMPLETED
        batch.save(update_fields=["rows_imported", "status", "updated_at"])

        exam.status = Exam.Status.MARKS_UPLOADED
        exam.save(update_fields=["status", "updated_at"])

        AuditLog.objects.create(
            school=exam.school,
            actor=user,
            action=AuditLog.Action.MARKS_UPLOADED,
            summary=f"Uploaded {result.rows_imported} rows for {exam}",
            target_model="exams.Exam",
            target_id=str(exam.pk),
            after={"file": batch.original_filename, "sha256": digest},
        )
    return batch, result


@transaction.atomic
def record_entry(exam, enrolment, presence, marks_text, user):
    """Corrects one student's row, e.g. from the resolution dashboard."""
    _ensure_unlocked(exam)
    marks, marked_absent = parse_marks_cell(marks_text)
    before, after = _apply_row(exam, enrolment, presence, marks, marked_absent, user)
    if before != after:
        AuditLog.objects.create(
            school=exam.school,
            actor=user,
            action=AuditLog.Action.MARKS_CHANGED,
            summary=f"{enrolment.student.full_name}: {exam}",
            target_model="exams.Exam",
            target_id=str(exam.pk),
            before=before,
            after=after,
        )
    return before, after
