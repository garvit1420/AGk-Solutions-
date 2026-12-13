"""Reads the demo college from .xlsx workbooks.

The sample workbooks are in ``backend/fixtures/demo_data``; ``seed_demo
--data-dir`` points at another folder with the same file, sheet and column
names. Every problem is reported with its file, sheet and row.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

EXAM = ["session", "section", "semester", "subject_code", "paper_code"]

#: file -> sheet -> required columns
LAYOUT = {
    "college.xlsx": {
        "college": ["field", "value"],
        "sessions": ["session", "starts_on", "ends_on", "current", "scheme", "term", "term_starts",
                     "term_ends", "passing_percent", "published_days_ago"],
        "grade_scale": ["grade", "min_percent", "max_percent", "passes", "grade_point"],
        "papers": ["session", "name", "code", "part", "max_marks"],
        "settings": ["key", "value"],
    },
    "departments_subjects.xlsx": {
        "departments": ["code", "name"],
        "subjects": ["code", "name", "department", "semester", "credits", "course_type", "order"],
        "sections": ["session", "name", "semester", "department"],
    },
    "teachers.xlsx": {
        "staff": ["username", "role", "first_name", "last_name"],
        "teachers": ["username", "first_name", "last_name", "department", "employee_no", "exam_cell"],
        "assignments": ["session", "section", "semester", "subject_code", "username"],
    },
    "students.xlsx": {
        "students": ["username", "admission_number", "enrollment_no", "first_name", "last_name",
                     "department", "semester"],
        "enrolments": ["session", "section", "semester", "admission_number", "roll_number", "enrolled_on"],
    },
    "marks.xlsx": {
        "exams": EXAM + ["held_on", "status"],
        "marks": EXAM + ["admission_number", "marks"],
        "planted_errors": ["rule"] + EXAM + ["admission_number", "other_section", "description"],
    },
    "fees.xlsx": {
        "demands": ["session", "admission_number", "label", "amount", "due_date"],
        "payments": ["session", "admission_number", "amount", "reference"],
    },
    "activity.xlsx": {
        "queries": ["username", "kind", "category", "description", "subject_code", "status", "remark", "proof"],
        "answer_sheets": ["username", "subject_code", "paper_code", "pages"],
    },
}


class DemoDataError(ValueError):
    pass


class Row:
    def __init__(self, where, values):
        self.where, self.values = where, values

    def fail(self, message):
        raise DemoDataError(f"{self.where}: {message}")

    def raw(self, column, required=True):
        value = self.values.get(column)
        if isinstance(value, str):
            value = value.strip()
        if value in (None, ""):
            if required:
                self.fail(f"'{column}' is empty")
            return None
        return value

    def text(self, column, required=True):
        value = self.raw(column, required)
        return "" if value is None else str(value)

    def number(self, column, required=True):
        value = self.raw(column, required)
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except InvalidOperation:
            self.fail(f"'{column}' must be a number, not {value!r}")

    def whole(self, column, required=True):
        value = self.number(column, required)
        if value is not None and value != value.to_integral_value():
            self.fail(f"'{column}' must be a whole number")
        return None if value is None else int(value)

    def day(self, column):
        value = self.raw(column)
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            self.fail(f"'{column}' must be a date (YYYY-MM-DD), not {value!r}")

    def flag(self, column):
        value = self.text(column).lower()
        if value not in ("yes", "no", "true", "false"):
            self.fail(f"'{column}' must be yes or no")
        return value in ("yes", "true")

    def lookup(self, mapping, key, what):
        if key not in mapping:
            shown = " / ".join(map(str, key)) if isinstance(key, tuple) else key
            self.fail(f"unknown {what} '{shown}'")
        return mapping[key]


def _read_sheet(sheet, where, columns):
    rows = sheet.iter_rows(values_only=True)
    header = [str(cell or "").strip().lower() for cell in next(rows, ())]
    missing = [c for c in columns if c not in header]
    if missing:
        raise DemoDataError(f"{where}: missing column(s) {', '.join(missing)}")
    return [
        Row(f"{where}, row {number}", dict(zip(header, values)))
        for number, values in enumerate(rows, start=2)
        if any(v not in (None, "") for v in values)
    ]


def load(folder):
    """``{sheet name: [Row, ...]}`` for every sheet of every workbook."""
    folder = Path(folder)
    if not folder.is_dir():
        raise DemoDataError(f"{folder} is not a folder.")
    data = {}
    for filename, sheets in LAYOUT.items():
        path = folder / filename
        if not path.is_file():
            raise DemoDataError(f"{path} is missing.")
        try:
            book = load_workbook(path, read_only=True, data_only=True)
        except (InvalidFileException, BadZipFile, KeyError) as exc:
            raise DemoDataError(f"{filename} is not a readable .xlsx file.") from exc
        try:
            for name, columns in sheets.items():
                if name not in book.sheetnames:
                    raise DemoDataError(f"{filename} has no sheet '{name}'.")
                data[name] = _read_sheet(book[name], f"{filename}, sheet '{name}'", columns)
        finally:
            book.close()
    return data
