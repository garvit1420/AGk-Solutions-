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
from . import stats
from .feedback import build_feedback

UPDATED_FIELDS = [
    "total_obtained", "total_max", "percent", "grade", "outcome", "subjects_failed", "missing_papers",
    "dept_rank", "dept_size", "college_rank", "college_size", "percentile", "mean", "std_dev",
    "variance", "z_score", "topper_marks", "topper_max", "topper_percentage", "feedback",
    "feedback_edited", "stale", "computed_at", "updated_at",
]


def _grading(school, scheme, config):
    """(grade_for, passing_percent). A school's saved setting wins; otherwise the
    exam scheme and its grade scale decide, as before."""
    overridden = set(
        SchoolSetting.objects.filter(
            school=school, key__in=["result.grade_bands", "result.passing_percentage"]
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

    return grade_for, passing


@transaction.atomic
def compute_results(term_id, department_id=None, user=None):
    """(Re)computes every result of the term and returns how many were written.

    With ``department_id`` only that department's rows are written; college-wide
    figures still use every student. Publication status is preserved, as is
    feedback a teacher has edited.
    """
    term = Term.objects.select_related("school", "exam_scheme__grade_scale").get(pk=term_id)
    school, scheme = term.school, term.exam_scheme
    config = load_settings(school)
    grade_for, passing = _grading(school, scheme, config)

    enrolments = {e.id: e for e in scheme_enrolments(school, term).select_related("student")}
    exams = list(
        Exam.objects.filter(
            school=school, component__term=term, component__counts_toward_total=True
        ).select_related("subject", "component")
    )
    papers_by_section = defaultdict(set)
    paper_names, subject_names = {}, {}
    for exam in exams:
        papers_by_section[exam.section_id].add((exam.subject_id, exam.component_id))
        paper_names[(exam.subject_id, exam.component_id)] = exam.component.name
        subject_names[exam.subject_id] = exam.subject.name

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

    targets = [
        i for i in totals
        if department_id is None or enrolments[i].student.department_id == int(department_id)
    ]
    existing = {
        r.enrolment_id: r
        for r in TermResult.objects.filter(school=school, term=term, enrolment_id__in=enrolments)
    }
    now = timezone.now()
    create, update, subject_rows_for = [], [], {}

    for enrolment_id in targets:
        obtained, maximum, percent = totals[enrolment_id]
        cohort = [totals[i][2] for i in cohorts[cohort_key(enrolment_id)]]
        figures = stats.summary(percent, cohort)
        section_id = enrolments[enrolment_id].section_id
        mine = {(r[1], r[2]): r for r in by_student[enrolment_id]}

        subjects = []
        for subject_id in sorted({s for s, _ in mine}, key=lambda s: subject_names[s]):
            subject_obtained, subject_max = subject_totals[(enrolment_id, subject_id)]
            subject_percent = stats.percent_of(subject_obtained, subject_max)
            subjects.append(
                {
                    "subject_id": subject_id,
                    "subject": subject_names[subject_id],
                    "obtained": subject_obtained,
                    "max": subject_max,
                    "percent": subject_percent,
                    "below_mean_papers": sorted(
                        paper_names[key]
                        for key in mine
                        if key[0] == subject_id
                        and paper_scores[key][enrolment_id] < paper_means[key] - 1e-9
                    ),
                }
            )
        failed = sum(1 for s in subjects if s["percent"] < passing)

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
        result.outcome = TermResult.Outcome.FAIL if failed else TermResult.Outcome.PASS
        result.subjects_failed = failed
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
            result.feedback = build_feedback(result, subjects)
        result.stale = False
        result.computed_at = now
        result.updated_at = now
        subject_rows_for[enrolment_id] = subjects

    TermResult.objects.bulk_create(create, batch_size=500)
    TermResult.objects.bulk_update(update, UPDATED_FIELDS, batch_size=200)

    # A student whose marks were all removed has no result to show any more.
    gone = [
        r.pk for i, r in existing.items()
        if i not in totals
        and (department_id is None or enrolments[i].student.department_id == int(department_id))
    ]
    TermResult.objects.filter(pk__in=gone).delete()

    results = create + update
    SubjectResult.objects.filter(school=school, term_result__in=[r.pk for r in results]).delete()
    SubjectResult.objects.bulk_create(
        [
            SubjectResult(
                school=school,
                term_result=result,
                subject_id=s["subject_id"],
                marks_obtained=s["obtained"],
                marks_max=s["max"],
                percent=s["percent"],
                grade=grade_for(s["percent"]),
                is_pass=s["percent"] >= passing,
            )
            for result in results
            for s in subject_rows_for[result.enrolment_id]
        ],
        batch_size=1000,
    )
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


def is_college_term(school):
    """Whether this school runs the college model (subjects belong to departments)."""
    from apps.academics.models import Subject

    return Subject.objects.filter(school=school, department__isnull=False).exists()
