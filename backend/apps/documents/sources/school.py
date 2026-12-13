"""The school's own records as information sources.

Information already in the system (students, computed results, subject marks,
exam timetables, fee eligibility) can be added to a project like any uploaded
file. It is taken as a snapshot, shown and linked the same way, and can be
refreshed. Results come from the school's existing result computation, so a
report card built here shows exactly the figures the Results screen shows.
"""

from decimal import Decimal

from apps.academics.models import Term
from apps.exams.models import Exam
from apps.fees.models import ExamEligibility
from apps.reports.models import SubjectResult, TermResult
from apps.schools.models import Enrolment, Section
from apps.schools.visibility import own_class_only

from .base import Extraction, SourceError, column_keys, profile_columns

DATASETS = {
    "students": {
        "label": "Students",
        "description": "Every active student of the current session: admission number, name, semester, roll number, guardian.",
        "needs_term": False,
    },
    "term_results": {
        "label": "Term results",
        "description": "Totals, percentage, grade and outcome from the college's result computation.",
        "needs_term": True,
    },
    "subject_marks": {
        "label": "Subject-wise marks",
        "description": "One row per student per subject: marks, maximum and grade. Use it for marks tables.",
        "needs_term": True,
    },
    "timetable": {
        "label": "Exam timetable",
        "description": "Subjects, papers and dates for a term. Use it for admit-card timetables.",
        "needs_term": True,
    },
    "eligibility": {
        "label": "Exam eligibility",
        "description": "Whether each student may sit the term's exams, with the reason when not.",
        "needs_term": True,
    },
}


def _num(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _table(labels, rows):
    keys = column_keys(labels)
    records = [{"_row": i, **dict(zip(keys, row))} for i, row in enumerate(rows, start=1)]
    return keys, labels, records


def _sections(school, user, params):
    allowed = own_class_only(school, user)
    sections = Section.objects.filter(school=school).select_related("class_level")
    if allowed is not None:
        sections = sections.filter(pk__in=allowed)
    if params.get("section"):
        sections = sections.filter(pk=params["section"])
        if not sections.exists():
            raise SourceError("You cannot use the records of that section.")
    elif params.get("class_level"):
        sections = sections.filter(class_level_id=params["class_level"])
    return sections


def _term(school, params):
    try:
        return Term.objects.select_related("exam_scheme__academic_year").get(school=school, pk=params.get("term"))
    except (Term.DoesNotExist, ValueError, TypeError):
        raise SourceError("Choose a term.") from None


def extract_school_dataset(school, user, dataset, params):
    if dataset not in DATASETS:
        raise SourceError("Unknown college dataset.")
    sections = _sections(school, user, params)
    describe = DATASETS[dataset]["label"]

    if dataset == "students":
        enrolments = (
            Enrolment.objects.filter(
                school=school, academic_year__is_current=True, status=Enrolment.Status.ACTIVE, section__in=sections
            )
            .select_related("student", "section__class_level")
            .order_by("section__class_level__number", "section__name", "roll_number")
        )
        labels = ["Admission No", "Student Name", "First Name", "Last Name", "Semester", "Section", "Semester & Section",
                  "Roll No", "Date of Birth", "Gender", "Guardian Name", "Guardian Phone"]
        rows = [
            [e.student.admission_number, e.student.full_name, e.student.first_name, e.student.last_name or None,
             e.section.class_level.number, e.section.name, f"{e.section.class_level.number}-{e.section.name}",
             e.roll_number, e.student.date_of_birth.isoformat() if e.student.date_of_birth else None,
             e.student.get_gender_display() or None, e.student.guardian_name or None, e.student.guardian_phone or None]
            for e in enrolments
        ]
    elif dataset == "term_results":
        term = _term(school, params)
        results = TermResult.objects.filter(school=school, term=term, enrolment__section__in=sections).select_related(
            "enrolment__student", "enrolment__section__class_level"
        ).order_by("enrolment__section__class_level__number", "enrolment__section__name", "enrolment__roll_number")
        if not params.get("include_drafts"):
            results = results.filter(status=TermResult.Status.PUBLISHED)
        describe = f"{term.name} results"
        labels = ["Admission No", "Student Name", "Semester & Section", "Roll No", "Total Obtained", "Total Maximum",
                  "Percentage", "Grade", "Outcome", "Subjects Failed", "Attendance %", "Coordinator Remark", "Result Status"]
        rows = [
            [r.enrolment.student.admission_number, r.enrolment.student.full_name,
             f"{r.enrolment.section.class_level.number}-{r.enrolment.section.name}", r.enrolment.roll_number,
             _num(r.total_obtained), _num(r.total_max), _num(r.percent), r.grade or None, r.get_outcome_display(),
             r.subjects_failed, _num(r.attendance_percent), r.class_teacher_remark or None, r.get_status_display()]
            for r in results
        ]
    elif dataset == "subject_marks":
        term = _term(school, params)
        subject_rows = SubjectResult.objects.filter(
            school=school, term_result__term=term, term_result__enrolment__section__in=sections
        ).select_related("subject", "term_result__enrolment__student").order_by(
            "term_result__enrolment__section_id", "term_result__enrolment__roll_number", "subject__display_order", "subject__name"
        )
        if not params.get("include_drafts"):
            subject_rows = subject_rows.filter(term_result__status=TermResult.Status.PUBLISHED)
        describe = f"{term.name} subject marks"
        labels = ["Admission No", "Subject", "Marks Obtained", "Maximum Marks", "Percentage", "Grade", "Result"]
        rows = [
            [s.term_result.enrolment.student.admission_number, s.subject.name,
             "AB" if s.was_absent else _num(s.marks_obtained), _num(s.marks_max), _num(s.percent), s.grade or None,
             "Pass" if s.is_pass else "Fail"]
            for s in subject_rows
        ]
    elif dataset == "timetable":
        term = _term(school, params)
        exams = Exam.objects.filter(school=school, component__term=term, section__in=sections).select_related(
            "subject", "component", "section__class_level"
        ).order_by("section__class_level__number", "section__name", "held_on", "subject__display_order")
        describe = f"{term.name} timetable"
        labels = ["Semester & Section", "Subject", "Paper", "Date", "Maximum Marks"]
        rows = [
            [f"{x.section.class_level.number}-{x.section.name}", x.subject.name, x.component.name,
             x.held_on.isoformat() if x.held_on else None, _num(x.component.max_marks)]
            for x in exams
        ]
    else:  # eligibility
        term = _term(school, params)
        decisions = ExamEligibility.objects.filter(school=school, term=term, enrolment__section__in=sections).select_related(
            "enrolment__student"
        )
        describe = f"{term.name} exam eligibility"
        labels = ["Admission No", "May Sit Exam", "Decision", "Reason"]
        rows = [
            [d.enrolment.student.admission_number, "Yes" if d.may_sit_exam else "No", d.get_decision_display(),
             (d.override_reason and f"Overridden: {d.override_reason}") or d.reason or None]
            for d in decisions
        ]

    if not rows:
        hint = " Only published results are included unless you choose to include drafts." if dataset in (
            "term_results", "subject_marks") and not params.get("include_drafts") else ""
        raise SourceError(f"There are no {DATASETS[dataset]['label'].lower()} for this selection yet.{hint}")
    keys, labels, records = _table(labels, rows)
    return Extraction(profile_columns(keys, labels, records), records, f"school:{dataset}", meta={"describe": describe})
