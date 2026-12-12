"""Excel marksheet for one paper: the third way into :func:`marks.upsert_marks`."""

from decimal import Decimal, InvalidOperation

from apps.ingestion.sheets import build_workbook, find_column, read_rows

from ..models import MarkEntry
from .marks import MarksInvalid, eligible_enrolments, parse_marks, upsert_marks


def template_bytes(paper):
    maximum = f"{paper.component.max_marks.normalize():f}"
    marks = {
        m.enrolment_id: m.marks_obtained
        for m in MarkEntry.objects.filter(school=paper.school_id, exam=paper, is_absent=False)
    }
    rows = [
        [
            e.roll_number,
            e.student.admission_number,
            e.student.full_name,
            float(marks[e.id]) if marks.get(e.id) is not None else None,
        ]
        for e in eligible_enrolments(paper)
    ]
    instructions = [
        f"{paper.subject.name} - {paper.component.name} - {paper.section}",
        "",
        f"Marks: a number from 0 to {maximum}. Leave empty if not marked.",
        "Do not change Roll No or Admission No. Do not add or remove columns.",
    ]
    headers = ["Roll No", "Admission No", "Student Name", f"Marks (max {maximum})"]
    return build_workbook(f"{paper.subject.code} {paper.section.name}", headers, rows, instructions)


def import_sheet(teacher, paper, uploaded_file):
    """Applies a filled-in sheet atomically. Raises MarksInvalid with sheet row numbers."""
    headers, raw_rows = read_rows(uploaded_file)
    roll_col = find_column(headers, "roll")
    admission_col = find_column(headers, "admission")
    marks_col = find_column(headers, "marks")
    if roll_col is None or marks_col is None:
        raise MarksInvalid(
            [{"row": 1, "student_id": None,
              "message": "Roll No and Marks columns are required. Use the downloaded template."}]
        )

    by_roll = {e.roll_number: e for e in eligible_enrolments(paper)}
    errors, rows, sheet_rows = [], [], []
    for row_number, values in raw_rows:
        cell = values.get(marks_col)
        if cell is None or (isinstance(cell, str) and not cell.strip()):
            continue
        raw_roll = values.get(roll_col)
        try:
            enrolment = by_roll[int(Decimal(str(raw_roll).strip()))]
        except (InvalidOperation, ValueError, KeyError):
            errors.append({"row": row_number, "student_id": None,
                           "message": f"Roll '{raw_roll}' is not in this section."})
            continue
        admission = str(values.get(admission_col) or "").strip() if admission_col else ""
        if admission and admission != enrolment.student.admission_number:
            errors.append({
                "row": row_number,
                "student_id": enrolment.student_id,
                "message": f"Roll {raw_roll} is {enrolment.student.admission_number}, not {admission}.",
            })
            continue
        rows.append({"student_id": enrolment.student_id, "marks": str(cell)})
        sheet_rows.append(row_number)

    if errors:
        # Still report value problems in the other rows, so one upload shows everything.
        for row_number, row in zip(sheet_rows, rows):
            try:
                parse_marks(row["marks"], paper.component.max_marks)
            except ValueError as exc:
                errors.append({"row": row_number, "student_id": row["student_id"], "message": str(exc)})
        raise MarksInvalid(sorted(errors, key=lambda e: e["row"]))
    try:
        reason = f"Uploaded sheet {uploaded_file.name}"[:200]
        return upsert_marks(teacher, paper, rows, reason=reason)
    except MarksInvalid as exc:
        for error in exc.errors:
            error["row"] = sheet_rows[error["row"]]
        raise
