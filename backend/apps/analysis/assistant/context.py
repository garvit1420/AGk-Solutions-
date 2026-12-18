"""What the study assistant knows about a student: marks and released feedback.

Nothing that identifies the student goes in. Only published results and
released analyses are read, so the assistant can never say more than the
student can already see.
"""

import re

from apps.core.settings_registry import get_setting, term_label
from apps.reports.college_api import results_on_hold
from apps.reports.models import TermResult
from apps.reports.services import tabulation
from apps.schools.models import Enrolment

from ..models import StudentWeakness, StudyAnalysis

ANALYSES = 10
WEAKNESSES = 20
REDACTED = "[removed]"
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.\w+")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?\d{5}[\s-]?\d{5}(?!\d)")


def identifiers(student):
    """Every string that would say who this student is, longest first."""
    user = student.user
    values = [
        student.first_name, student.last_name, student.admission_number, student.enrollment_no,
        student.guardian_name, student.guardian_email, student.guardian_phone,
    ]
    if user is not None:
        values += [user.username, user.email, user.first_name, user.last_name]
    values += [word for name in (student.first_name, student.last_name, student.guardian_name)
               for word in name.split()]
    # A short roll number such as "7" would blank every 7 in a question.
    values += [
        str(roll) for roll in Enrolment.objects.filter(student=student).values_list("roll_number", flat=True)
        if len(str(roll)) >= 4
    ]
    return sorted({v.strip() for v in values if v and len(v.strip()) > 1}, key=len, reverse=True)


def scrubber(student):
    """A function that removes the student's identifiers from free text."""
    words = identifiers(student)
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(map(re.escape, words)) + r")(?!\w)", re.IGNORECASE
    ) if words else None

    def scrub(text):
        text = PHONE.sub(REDACTED, EMAIL.sub(REDACTED, text or ""))
        return pattern.sub(REDACTED, text) if pattern else text

    return scrub


def _results(student, school):
    if results_on_hold(school, student):
        return []
    published = TermResult.objects.filter(
        school=school, enrolment__student=student, status=TermResult.Status.PUBLISHED
    ).select_related("term", "school")
    count_backlogs = get_setting(school, "grading.backlog_counts_in_sgpa")
    return [
        tabulation.tabulation(published, row["semester"], count_backlogs)
        for row in tabulation.semesters(published, count_backlogs)
    ]


SUBJECT_FIELDS = (
    "subject", "internal", "external", "practical", "total", "max", "grade", "status", "credits", "attempt",
)


def _went_well(result):
    """Older analyses have no list of their own, so their strong topics stand in."""
    if "went_well" in result:
        return result["went_well"]
    return [
        {"topic": t.get("name", ""), "detail": "Strong"}
        for t in result.get("topics", [])
        if t.get("strength") == "strong"
    ]


def build_student_study_context(student):
    school = student.school
    scrub = scrubber(student)
    sheets = _results(student, school)
    latest = sheets[-1] if sheets else None

    analyses = (
        StudyAnalysis.objects.filter(
            school=school, student=student, status=StudyAnalysis.Status.RELEASED
        )
        .select_related("subject")
        .order_by("-released_at", "-id")[:ANALYSES]
    )
    feedback = [
        {
            "subject": analysis.subject.name,
            "teacher_note": scrub(analysis.teacher_note),
            "went_well": [
                {key: scrub(str(item.get(key, ""))) for key in ("topic", "detail")}
                for item in _went_well(analysis.result_json or {})
            ],
            "gaps": [
                {key: scrub(str(gap.get(key, ""))) for key in ("topic", "missing")}
                for gap in (analysis.result_json or {}).get("gaps", [])
            ],
            "improvement_areas": [
                {key: scrub(str(area.get(key, ""))) for key in ("topic", "why", "what_to_practice")}
                for area in (analysis.result_json or {}).get("improvement_areas", [])
            ],
        }
        for analysis in analyses
    ]
    weaknesses = StudentWeakness.objects.filter(school=school, student=student).select_related("subject")

    return {
        "period_name": term_label(school),
        "current_semester": student.semester,
        "sgpa": latest["sgpa"] if latest else None,
        "cgpa": latest["cgpa"] if latest else None,
        "credits_earned": sum(sheet["credits_earned"] for sheet in sheets),
        "semesters": [
            {
                "semester": sheet["semester"],
                "sgpa": sheet["sgpa"],
                "status": sheet["status"],
                "subjects": [{key: row[key] for key in SUBJECT_FIELDS} for row in sheet["subjects"]],
            }
            for sheet in sheets
        ],
        "backlogs": [
            {"subject": b["subject"], "semester": b["semester"], "attempts": b["attempts"]}
            for b in (latest["backlogs"] if latest else [])
        ],
        "released_feedback": feedback,
        "recurring_weak_topics": [
            {"subject": w.subject.name, "topic": scrub(w.topic), "times_seen": w.times_seen}
            for w in weaknesses[:WEAKNESSES]
        ],
    }
