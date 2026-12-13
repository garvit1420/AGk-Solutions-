"""Bulk student onboarding from a spreadsheet.

One row creates one student and enrols them in a class and section for the
current academic year. Like the marks upload, the whole sheet is validated
before anything is written, and one bad row rejects the lot, so a school never
ends up with half a class imported.

Classes and sections named in the sheet are created if they do not exist yet,
which lets a brand-new school load its entire roll in a single upload.
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from apps.audit.models import AuditLog
from apps.ingestion.models import DataKind, UploadBatch
from apps.ingestion.sheets import build_workbook, find_column, read_rows

from .models import AcademicYear, ClassLevel, Enrolment, Section, Student, phone_validator

HEADERS = [
    "Admission No",
    "First Name",
    "Last Name",
    "Gender (M/F/O)",
    "Date of Birth (DD/MM/YYYY)",
    "Semester (1-12)",
    "Section",
    "Roll No (optional)",
    "Guardian Name",
    "Guardian Phone",
    "Guardian Email",
]

INSTRUCTIONS = [
    "Student list. One row per student. Fill the sheet and upload it on the Students page.",
    "",
    "Required: Admission No, First Name, Semester, Section.",
    "Admission No must be unique in the college. A student already on record is rejected.",
    "Semester is a number from 1 to 12. Section is a letter such as A. Both are created if new.",
    "Roll No is optional: leave it empty and the next free roll number in the section is used.",
    "Date of Birth as DD/MM/YYYY or YYYY-MM-DD. Guardian Phone is a 10-digit mobile number.",
    "Do not rename or remove the column headings.",
    "If any row has a problem the whole sheet is rejected, so nothing is half-imported.",
]

_GENDER_WORDS = {
    "m": Student.Gender.MALE,
    "male": Student.Gender.MALE,
    "boy": Student.Gender.MALE,
    "f": Student.Gender.FEMALE,
    "female": Student.Gender.FEMALE,
    "girl": Student.Gender.FEMALE,
    "o": Student.Gender.OTHER,
    "other": Student.Gender.OTHER,
}
_SECTION_RE = re.compile(r"^[A-Za-z0-9]{1,10}$")
_MAX_ROLL = 9999


class NoCurrentYear(Exception):
    """The school has no current academic year to enrol students into."""


@dataclass
class ParsedStudent:
    row_number: int
    admission_number: str
    first_name: str
    last_name: str
    gender: str
    date_of_birth: date | None
    class_number: int
    section_name: str
    roll_number: int | None
    guardian_name: str
    guardian_phone: str
    guardian_email: str


@dataclass
class ImportResult:
    rows_total: int = 0
    students_created: int = 0
    classes_created: int = 0
    sections_created: int = 0
    errors: list = field(default_factory=list)

    def error(self, row, column, message):
        self.errors.append({"row": row, "column": column, "message": message})


def template_bytes():
    return build_workbook("Students", HEADERS, [], INSTRUCTIONS)


# --- Cell parsing ---------------------------------------------------------


def _text(value):
    """A cell as clean text. Excel stores 1001 as a number, not "1001"."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_class(value):
    text = _text(value)
    match = re.fullmatch(r"(?:(?:semester|sem|class)\s*)?(\d{1,2})", text, flags=re.IGNORECASE)
    if not match or not 1 <= int(match.group(1)) <= 12:
        raise ValueError(f"'{text}' is not a semester from 1 to 12.")
    return int(match.group(1))


def _parse_date(value):
    if value is None or _text(value) == "":
        return None
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    else:
        text = _text(value)
        for pattern in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(text, pattern).date()
                break
            except ValueError:
                continue
        else:
            raise ValueError(f"'{text}' is not a date. Use DD/MM/YYYY.")
    if parsed > date.today():
        raise ValueError("Date of birth is in the future.")
    if parsed.year < 1990:
        raise ValueError(f"Date of birth {parsed.year} looks wrong.")
    return parsed


def _parse_roll(value):
    text = _text(value)
    if not text:
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"'{text}' is not a roll number.") from None
    if number != number.to_integral_value() or not 1 <= number <= _MAX_ROLL:
        raise ValueError(f"Roll number must be a whole number from 1 to {_MAX_ROLL}.")
    return int(number)


def _parse_gender(value):
    text = _text(value).lower()
    if not text:
        return ""
    if text not in _GENDER_WORDS:
        raise ValueError(f"'{_text(value)}' is not M, F or O.")
    return _GENDER_WORDS[text]


def _parse_phone(value):
    text = re.sub(r"[\s-]", "", _text(value))
    if not text:
        return ""
    try:
        phone_validator(text)
    except ValidationError:
        raise ValueError("Enter a 10-digit Indian mobile number.") from None
    return text


def _parse_email(value):
    text = _text(value)
    if not text:
        return ""
    try:
        validate_email(text)
    except ValidationError:
        raise ValueError(f"'{text}' is not a valid email address.") from None
    return text


# --- Whole-sheet validation -----------------------------------------------


def parse_student_sheet(school, uploaded_file):
    """Validates every row before anything is written. Returns (rows, result)."""
    result = ImportResult()
    headers, raw_rows = read_rows(uploaded_file)
    result.rows_total = len(raw_rows)

    columns = {
        "admission": find_column(headers, "admission"),
        "first": find_column(headers, "firstname", "first"),
        "last": find_column(headers, "lastname", "last"),
        "gender": find_column(headers, "gender"),
        "dob": find_column(headers, "dateofbirth", "dob"),
        "class": find_column(headers, "semester", "class"),
        "section": find_column(headers, "section"),
        "roll": find_column(headers, "roll"),
        "guardian_name": find_column(headers, "guardianname"),
        "guardian_phone": find_column(headers, "guardianphone"),
        "guardian_email": find_column(headers, "guardianemail"),
    }
    required = {"admission": "Admission No", "first": "First Name", "class": "Semester", "section": "Section"}
    missing = [label for key, label in required.items() if columns[key] is None]
    if missing:
        result.error(1, ", ".join(missing), "Required column not found. Use the downloaded template.")
        return [], result

    def cell(values, key):
        column = columns[key]
        return values.get(column) if column else None

    existing_admissions = set(
        Student.objects.filter(school=school).values_list("admission_number", flat=True)
    )
    seen_admissions = set()
    parsed = []

    for row_number, values in raw_rows:
        problems = len(result.errors)

        admission = _text(cell(values, "admission"))
        if not admission:
            result.error(row_number, "Admission No", "Admission number is required.")
        elif len(admission) > 30:
            result.error(row_number, "Admission No", "Admission number is longer than 30 characters.")
        elif admission in existing_admissions:
            result.error(row_number, "Admission No", f"'{admission}' is already a student of this college.")
        elif admission in seen_admissions:
            result.error(row_number, "Admission No", f"'{admission}' appears more than once in this sheet.")
        seen_admissions.add(admission)

        first = _text(cell(values, "first"))
        last = _text(cell(values, "last"))
        if not first:
            result.error(row_number, "First Name", "First name is required.")
        if len(first) > 100 or len(last) > 100:
            result.error(row_number, "First Name", "Names can be at most 100 characters.")

        parsed_fields = {}
        for key, column, parser in (
            ("gender", "Gender", _parse_gender),
            ("dob", "Date of Birth", _parse_date),
            ("class", "Semester", _parse_class),
            ("roll", "Roll No", _parse_roll),
            ("guardian_phone", "Guardian Phone", _parse_phone),
            ("guardian_email", "Guardian Email", _parse_email),
        ):
            try:
                parsed_fields[key] = parser(cell(values, key))
            except ValueError as exc:
                result.error(row_number, column, str(exc))

        section = _text(cell(values, "section")).upper()
        if not _SECTION_RE.match(section):
            result.error(row_number, "Section", "Section must be 1-10 letters or digits, e.g. A.")

        guardian_name = _text(cell(values, "guardian_name"))
        if len(guardian_name) > 200:
            result.error(row_number, "Guardian Name", "Guardian name is longer than 200 characters.")

        if len(result.errors) > problems:
            continue
        parsed.append(
            ParsedStudent(
                row_number=row_number,
                admission_number=admission,
                first_name=first,
                last_name=last,
                gender=parsed_fields["gender"],
                date_of_birth=parsed_fields["dob"],
                class_number=parsed_fields["class"],
                section_name=section,
                roll_number=parsed_fields["roll"],
                guardian_name=guardian_name,
                guardian_phone=parsed_fields["guardian_phone"],
                guardian_email=parsed_fields["guardian_email"],
            )
        )

    _assign_rolls(school, parsed, result)
    return parsed, result


def _assign_rolls(school, parsed, result):
    """Checks explicit roll numbers for clashes, then numbers the blanks.

    Explicit rolls are settled first so an automatic number can never take one
    that a later row asked for by name.
    """
    year = AcademicYear.objects.filter(school=school, is_current=True).first()
    taken = {}  # (class, section) -> set of rolls already used
    if year:
        for number, name, roll in Enrolment.objects.filter(
            school=school, academic_year=year
        ).values_list("section__class_level__number", "section__name", "roll_number"):
            taken.setdefault((number, name), set()).add(roll)

    for row in parsed:
        if row.roll_number is None:
            continue
        used = taken.setdefault((row.class_number, row.section_name), set())
        if row.roll_number in used:
            result.error(
                row.row_number,
                "Roll No",
                f"Roll {row.roll_number} is already taken in {row.class_number}-{row.section_name}.",
            )
        used.add(row.roll_number)

    for row in parsed:
        if row.roll_number is not None:
            continue
        used = taken.setdefault((row.class_number, row.section_name), set())
        row.roll_number = max(used, default=0) + 1
        used.add(row.roll_number)
        if row.roll_number > _MAX_ROLL:
            result.error(row.row_number, "Roll No", "This section has run out of roll numbers.")


# --- Writing --------------------------------------------------------------


def import_student_sheet(school, uploaded_file, user):
    """Parses and, if every row is valid, creates the students atomically."""
    year = AcademicYear.objects.filter(school=school, is_current=True).first()
    if year is None:
        raise NoCurrentYear(
            "This college has no current academic year. Create one before adding students."
        )

    parsed, result = parse_student_sheet(school, uploaded_file)

    uploaded_file.seek(0)
    digest = hashlib.sha256(uploaded_file.read()).hexdigest()
    uploaded_file.seek(0)

    with transaction.atomic():
        batch = UploadBatch.objects.create(
            school=school,
            data_kind=DataKind.STUDENTS,
            original_filename=uploaded_file.name[:255],
            stored_file=uploaded_file,
            file_sha256=digest,
            academic_year=year,
            uploaded_by=user,
            rows_total=result.rows_total,
            rows_rejected=len(result.errors),
            error_report=result.errors,
            status=UploadBatch.Status.FAILED if result.errors else UploadBatch.Status.PROCESSING,
        )
        if result.errors:
            return batch, result

        levels = {c.number: c for c in ClassLevel.objects.filter(school=school)}
        sections = {
            (s.class_level.number, s.name): s
            for s in Section.objects.filter(school=school).select_related("class_level")
        }
        for row in parsed:
            level = levels.get(row.class_number)
            if level is None:
                level = levels[row.class_number] = ClassLevel.objects.create(
                    school=school, number=row.class_number
                )
                result.classes_created += 1
            if (row.class_number, row.section_name) not in sections:
                sections[(row.class_number, row.section_name)] = Section.objects.create(
                    school=school, class_level=level, name=row.section_name
                )
                result.sections_created += 1

        Student.objects.bulk_create(
            [
                Student(
                    school=school,
                    admission_number=row.admission_number,
                    first_name=row.first_name,
                    last_name=row.last_name,
                    gender=row.gender,
                    date_of_birth=row.date_of_birth,
                    guardian_name=row.guardian_name,
                    guardian_phone=row.guardian_phone,
                    guardian_email=row.guardian_email,
                )
                for row in parsed
            ],
            batch_size=500,
        )
        # Looked up again rather than trusting bulk_create to return ids, which
        # not every database does.
        student_ids = dict(
            Student.objects.filter(
                school=school, admission_number__in=[r.admission_number for r in parsed]
            ).values_list("admission_number", "id")
        )
        Enrolment.objects.bulk_create(
            [
                Enrolment(
                    school=school,
                    student_id=student_ids[row.admission_number],
                    academic_year=year,
                    section=sections[(row.class_number, row.section_name)],
                    roll_number=row.roll_number,
                )
                for row in parsed
            ],
            batch_size=500,
        )
        result.students_created = len(parsed)

        batch.rows_imported = len(parsed)
        batch.status = UploadBatch.Status.COMPLETED
        batch.save(update_fields=["rows_imported", "status", "updated_at"])
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.STUDENTS_IMPORTED,
            summary=f"Imported {len(parsed)} students into {year.name}",
            target_model="ingestion.UploadBatch",
            target_id=str(batch.pk),
            after={
                "file": batch.original_filename,
                "sha256": digest,
                "classes_created": result.classes_created,
                "sections_created": result.sections_created,
            },
        )
    return batch, result
