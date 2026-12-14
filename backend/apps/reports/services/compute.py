"""Computes a term's results, cohort statistics and written feedback."""

from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.academics.models import Term
from apps.audit.models import AuditLog
from apps.core.models import SchoolSetting
from apps.core.settings_registry import load_settings
from apps.exams.models import Exam
from apps.fees.services import scheme_enrolments

from ..models import SubjectResult, TermResult
from . import grading, history, stats
from .feedback import build_feedback

UPDATED_FIELDS = [
    "total_obtained", "total_max", "percent", "grade", "outcome", "subjects_failed", "missing_papers",
    "dept_rank", "dept_size", "college_rank", "college_size", "percentile", "mean", "std_dev",
    "variance", "z_score", "topper_marks", "topper_max", "topper_percentage", "feedback",
    "feedback_edited", "stale", "computed_at", "updated_at",
    "sgpa", "cgpa", "credits_total", "credits_earned",
]

SUBJECT_FIELDS = [
    "marks_obtained", "marks_max", "percent", "grade", "is_pass", "internal", "external",
    "practical", "status", "grade_point", "credits", "attempt",
]


def _grading(school, scheme, config):
    """(grade_for, passing_percent, rules). A school's saved setting wins; otherwise the
    exam scheme and its grade scale decide, as before."""
    overridden = set(
        SchoolSetting.objects.filter(
            school=school,
            key__in=[
                "result.grade_bands",
                "result.passing_percentage",
                "grading.component_min_percent",
                "grading.total_min_percent",
            ],
        ).values_list("key", flat=True)
    )
    if "result.grade_bands" in overridden:
        bands = [(grade, Decimal(str(low))) for grade, low in config["result.grade_bands"]]
    else:
        bands = list(scheme.grade_scale.bands.values_list("grade", "min_percent"))
    bands.sort(key=lambda band: -band[1])
    passing = (
        Decimal(str(config["result.passing_percentage"]))
        if "result.passing_percentage" in overridden
        else scheme.passing_percent
    )

    def grade_for(percent):
        return next((grade for grade, low in bands if percent >= low), "")

    scale = list(scheme.grade_scale.bands.values_list("grade", "grade_point", "is_pass", "min_percent"))
    points = {grade: point for grade, point, _, _ in scale}
    fails = sorted((low, grade) for grade, _, is_pass, low in scale if not is_pass)
    # Unset, the grading minimums follow the passing percentage already in force.
    rules = {
        "total_min": (
            Decimal(str(config["grading.total_min_percent"]))
            if "grading.total_min_percent" in overridden
            else passing
        ),
        "component_min": (
            config["grading.component_min_percent"]
            if "grading.component_min_percent" in overridden
            else dict.fromkeys(grading.PARTS, passing)
        ),
        "points": points,
        "fail_grade": fails[0][1] if fails else (bands[-1][0] if bands else ""),
        "count_backlogs": config["grading.backlog_counts_in_sgpa"],
    }
    return grade_for, passing, rules


@transaction.atomic
def compute_results(term_id, department_id=None, user=None, student_id=None, semester=None, section_id=None):
    """(Re)computes every result of the term and returns how many were written.

    With ``department_id`` only that department's rows are written; college-wide
    figures still use every student. ``student_id`` narrows it to one student.
    ``semester`` and ``section_id`` narrow the rows written to those sections.
    Publication status is preserved, as is feedback a teacher has edited.
    """
    term = Term.objects.select_related("school", "exam_scheme__grade_scale").get(pk=term_id)
    school, scheme = term.school, term.exam_scheme
    config = load_settings(school)
    grade_for, _, rules = _grading(school, scheme, config)

    enrolments = {
        e.id: e
        for e in scheme_enrolments(school, term).select_related("student", "section__class_level")
    }
    exams = list(
        Exam.objects.filter(
            school=school, component__term=term, component__counts_toward_total=True
        ).select_related("subject", "component")
    )
    papers_by_section = defaultdict(set)
    paper_names, subject_names, subjects_by_id, part_of = {}, {}, {}, {}
    for exam in exams:
        papers_by_section[exam.section_id].add((exam.subject_id, exam.component_id))
        paper_names[(exam.subject_id, exam.component_id)] = exam.component.name
        subject_names[exam.subject_id] = exam.subject.name
        subjects_by_id[exam.subject_id] = exam.subject
        part_of[exam.component_id] = exam.component.part or "external"

    marks = [m for m in stats.term_marks(school, term) if m[0] in enrolments]
    by_student = defaultdict(list)
    paper_scores = defaultdict(dict)  # (subject, component) -> {enrolment: percent}
    for row in marks:
        enrolment_id, subject_id, component_id, obtained, maximum = row
        by_student[enrolment_id].append(row)
        paper_scores[(subject_id, component_id)][enrolment_id] = float(obtained / maximum * 100)
    paper_means = {key: stats.mean(list(scores.values())) for key, scores in paper_scores.items()}

    totals = {}
    for enrolment_id, rows in by_student.items():
        obtained = sum(r[3] for r in rows)
        maximum = sum(r[4] for r in rows)
        totals[enrolment_id] = (obtained, maximum, stats.percent_of(obtained, maximum))

    def cohort_key(enrolment_id):
        student = enrolments[enrolment_id].student
        return (student.department_id, student.semester)

    cohorts = defaultdict(list)
    for enrolment_id in totals:
        cohorts[cohort_key(enrolment_id)].append(enrolment_id)
    college = [t[2] for t in totals.values()]

    def topper(ids):
        best = max(ids, key=lambda i: (totals[i][2], totals[i][0]))
        return totals[best]

    college_top = topper(totals) if totals else None
    department_tops = {key: topper(ids) for key, ids in cohorts.items()}
    subject_totals = stats.subject_totals(marks)

    def wanted(enrolment_id):
        student = enrolments[enrolment_id].student
        if student_id is not None and student.pk != int(student_id):
            return False
        if semester is not None and enrolments[enrolment_id].section.class_level.number != semester:
            return False
        if section_id is not None and enrolments[enrolment_id].section_id != section_id:
            return False
        return department_id is None or student.department_id == int(department_id)

    targets = [i for i in totals if wanted(i)]
    existing = {
        r.enrolment_id: r
        for r in TermResult.objects.filter(school=school, term=term, enrolment_id__in=enrolments)
    }
    now = timezone.now()
    create, update, subject_rows_for = [], [], {}

    # Earlier sittings, for attempt numbers, backlogs and the cumulative average.
    this_term = (scheme.academic_year.start_date, term.sequence)
    earlier = defaultdict(list)
    for row in history.rows_for(
        TermResult.objects.filter(
            school=school, enrolment__student_id__in=[enrolments[i].student_id for i in targets]
        ).exclude(term=term)
    ):
        if history.when(row) < this_term:
            earlier[row["term_result__enrolment__student_id"]].append(row)

    for enrolment_id in targets:
        obtained, maximum, percent = totals[enrolment_id]
        cohort = [totals[i][2] for i in cohorts[cohort_key(enrolment_id)]]
        figures = stats.summary(percent, cohort)
        section_id = enrolments[enrolment_id].section_id
        mine = {(r[1], r[2]): r for r in by_student[enrolment_id]}

        past = earlier[enrolments[enrolment_id].student_id]
        passed_before = {
            k for k, row in grading.latest_attempts(past).items() if row["status"] == grading.PASS
        }
        section_papers = papers_by_section[section_id]
        entered = {key[0] for key in mine}
        # A subject with no mark at all is shown as incomplete, unless it is
        # optional or was already passed (a supplementary term, say).
        taken = entered | {
            subject_id
            for subject_id, _ in section_papers
            if not subjects_by_id[subject_id].is_optional and subject_id not in passed_before
        }

        subjects = []
        for subject_id in sorted(taken, key=lambda s: subject_names[s]):
            subject_obtained, subject_max = subject_totals.get(
                (enrolment_id, subject_id), (Decimal("0"), Decimal("0"))
            )
            subject_percent = stats.percent_of(subject_obtained, subject_max)
            parts = {}
            for key, row in mine.items():
                if key[0] != subject_id:
                    continue
                got, out_of = parts.get(part_of[key[1]], (Decimal("0"), Decimal("0")))
                parts[part_of[key[1]]] = (got + row[3], out_of + row[4])
            missing = any(key[0] == subject_id and key not in mine for key in section_papers)
            status = grading.subject_status(
                parts, missing, subject_percent, rules["component_min"], rules["total_min"]
            )
            grade = ""
            grade_point = None
            if status == grading.PASS:
                grade = grade_for(subject_percent)
                grade_point = rules["points"].get(grade)
            elif status == grading.BACKLOG:
                grade = rules["fail_grade"]
                grade_point = Decimal("0")
            subjects.append(
                {
                    "subject_id": subject_id,
                    "subject": subject_names[subject_id],
                    "obtained": subject_obtained if subject_id in entered else None,
                    "max": subject_max,
                    "percent": subject_percent if subject_id in entered else None,
                    "parts": {part: got for part, (got, _) in parts.items()},
                    "status": status,
                    "grade": grade,
                    "grade_point": grade_point,
                    "credits": subjects_by_id[subject_id].credits,
                    "attempt": 1 + sum(1 for row in past if row["subject_id"] == subject_id),
                    "below_mean_papers": sorted(
                        paper_names[key]
                        for key in mine
                        if key[0] == subject_id
                        and paper_scores[key][enrolment_id] < paper_means[key] - 1e-9
                    ),
                }
            )
        failed = sum(1 for s in subjects if s["status"] == grading.BACKLOG)
        incomplete = any(s["status"] == grading.INCOMPLETE for s in subjects)
        result = existing.get(enrolment_id)
        if result is None:
            result = TermResult(
                school=school, academic_year=scheme.academic_year, enrolment_id=enrolment_id, term=term
            )
            create.append(result)
        else:
            update.append(result)
        result.total_obtained = obtained
        result.total_max = maximum
        result.percent = percent
        result.grade = grade_for(percent)
        if failed:
            result.outcome = TermResult.Outcome.FAIL
        elif incomplete:
            result.outcome = TermResult.Outcome.INCOMPLETE
        else:
            result.outcome = TermResult.Outcome.PASS
        result.subjects_failed = failed
        rows = [(s["credits"], s["grade_point"], s["status"]) for s in subjects]
        # An average over a half-marked semester would mislead, so there is none.
        result.sgpa = None if incomplete else grading.grade_point_average(rows, rules["count_backlogs"])
        result.cgpa = grading.cumulative(past + subjects, rules["count_backlogs"])
        result.credits_total = sum((s["credits"] for s in subjects), Decimal("0"))
        result.credits_earned = sum(
            (s["credits"] for s in subjects if s["status"] == grading.PASS), Decimal("0")
        )
        result.missing_papers = len(papers_by_section[section_id] - set(mine))
        result.dept_rank, result.dept_size = figures["rank"], figures["size"]
        result.college_rank = stats.competition_rank(percent, college)
        result.college_size = len(college)
        for field in ("percentile", "mean", "std_dev", "variance", "z_score"):
            setattr(result, field, stats.two_places(figures[field]))
        result.topper_marks, result.topper_max, result.topper_percentage = college_top
        # Department topper marks are only quoted in the feedback text.
        result.dept_topper_marks, result.dept_topper_max, _ = department_tops[cohort_key(enrolment_id)]
        if not result.feedback_edited:
            result.feedback = build_feedback(result, [s for s in subjects if s["percent"] is not None])
        result.stale = False
        result.computed_at = now
        result.updated_at = now
        subject_rows_for[enrolment_id] = subjects

    TermResult.objects.bulk_create(create, batch_size=500)
    TermResult.objects.bulk_update(update, UPDATED_FIELDS, batch_size=200)

    # A student whose marks were all removed has no result to show any more.
    gone = [r.pk for i, r in existing.items() if i not in totals and wanted(i)]
    TermResult.objects.filter(pk__in=gone).delete()

    results = create + update
    _write_subject_rows(school, results, subject_rows_for)
    AuditLog.objects.create(
        school=school,
        actor=user,
        action=AuditLog.Action.RESULTS_COMPUTED,
        summary=f"Computed {len(results)} results for {term}",
        target_model="academics.Term",
        target_id=str(term.pk),
        after={"computed": len(results), "department": department_id},
    )
    return len(results)


def _write_subject_rows(school, results, subject_rows_for):
    """Updates rows in place: student queries point at them, so ids must survive."""
    existing = {
        (row.term_result_id, row.subject_id): row
        for row in SubjectResult.objects.filter(school=school, term_result__in=[r.pk for r in results])
    }
    create, update = [], []
    for result in results:
        for s in subject_rows_for[result.enrolment_id]:
            row = existing.pop((result.pk, s["subject_id"]), None)
            if row is None:
                row = SubjectResult(school=school, term_result=result, subject_id=s["subject_id"])
                create.append(row)
            else:
                update.append(row)
            row.marks_obtained = s["obtained"]
            row.marks_max = s["max"]
            row.percent = s["percent"]
            row.grade = s["grade"]
            row.is_pass = s["status"] == grading.PASS
            for part in grading.PARTS:
                setattr(row, part, s["parts"].get(part))
            row.status = s["status"]
            row.grade_point = s["grade_point"]
            row.credits = s["credits"]
            row.attempt = s["attempt"]
    SubjectResult.objects.bulk_create(create, batch_size=1000)
    SubjectResult.objects.bulk_update(update, SUBJECT_FIELDS, batch_size=500)
    SubjectResult.objects.filter(pk__in=[row.pk for row in existing.values()]).delete()


def is_college_term(school):
    """Whether this school runs the college model (subjects belong to departments)."""
    from apps.academics.models import Subject

    return Subject.objects.filter(school=school, department__isnull=False).exists()
