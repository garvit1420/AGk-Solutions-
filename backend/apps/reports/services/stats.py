"""Cohort statistics for students.

The pure functions implement the definitions exactly; everything below them
only gathers the numbers they are applied to.

* Department cohort: same department and semester in the term.
* College cohort: every student with a result in the term.
* Variance is the population variance: the cohort is the whole population.
"""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from math import sqrt

from ..models import TermResult

TWO_PLACES = Decimal("0.01")
BIN_WIDTH = 10
BINS = list(range(0, 100, BIN_WIDTH))


# --- Pure functions ---------------------------------------------------------


def mean(values):
    return sum(values) / len(values) if values else 0


def variance(values):
    if not values:
        return 0
    average = mean(values)
    return sum((x - average) ** 2 for x in values) / len(values)


def std_dev(values):
    return sqrt(variance(values))


def z_score(x, average, deviation):
    return (x - average) / deviation if deviation else 0


def competition_rank(x, values):
    """RANK(): one more than the number of strictly higher scores, so ties share."""
    return 1 + sum(1 for other in values if other > x)


def percentile(x, values):
    if not values:
        return 0
    below = sum(1 for other in values if other < x)
    equal = sum(1 for other in values if other == x)
    return 100 * (below + 0.5 * equal) / len(values)


def bin_index(score):
    """Which histogram bin a percentage falls in; 100 belongs to the last one."""
    return max(0, min(int(score // BIN_WIDTH), len(BINS) - 1))


def distribution(values, you):
    counts = [0] * len(BINS)
    for value in values:
        counts[bin_index(value)] += 1
    return {"bins": BINS, "counts": counts, "you_bin": bin_index(you)}


def two_places(value):
    return Decimal(str(value)).quantize(TWO_PLACES, ROUND_HALF_UP)


def summary(x, values):
    """Every per-student figure for one score within one cohort, as floats."""
    floats = [float(v) for v in values]
    x = float(x)
    average, deviation = mean(floats), std_dev(floats)
    return {
        "rank": competition_rank(x, floats),
        "size": len(floats),
        "percentile": percentile(x, floats),
        "mean": average,
        "std_dev": deviation,
        "variance": variance(floats),
        "z_score": z_score(x, average, deviation),
    }


# --- Gathering --------------------------------------------------------------


def term_marks(school, term):
    """Every counting mark of the term as plain tuples.

    A mark recorded against a student of another section (rule R04) is left
    out: it is not one of that student's papers.
    """
    from apps.exams.models import MarkEntry

    rows = (
        MarkEntry.objects.filter(
            school=school,
            exam__component__term=term,
            exam__component__counts_toward_total=True,
            is_absent=False,
            marks_obtained__isnull=False,
        )
        .values_list(
            "enrolment_id",
            "enrolment__section_id",
            "exam__section_id",
            "exam__subject_id",
            "exam__component_id",
            "marks_obtained",
            "exam__component__max_marks",
        )
    )
    return [
        (enrolment_id, subject_id, component_id, marks, maximum)
        for enrolment_id, own_section, exam_section, subject_id, component_id, marks, maximum in rows
        if own_section == exam_section
    ]


def subject_totals(marks):
    """{(enrolment_id, subject_id): [obtained, maximum]}."""
    totals = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    for enrolment_id, subject_id, _, obtained, maximum in marks:
        entry = totals[(enrolment_id, subject_id)]
        entry[0] += obtained
        entry[1] += maximum
    return totals


def percent_of(obtained, maximum):
    return two_places(obtained / maximum * 100) if maximum else Decimal("0.00")


def _topper(results):
    """Marks and percentage of the best score. Deliberately nothing about who."""
    if not results:
        return None
    best = max(results, key=lambda r: (r["percent"], r["total_obtained"]))
    return {
        "marks": float(best["total_obtained"]),
        "max": float(best["total_max"]),
        "percentage": float(best["percent"]),
    }


def student_stats(result, student):
    """The /api/me/stats/ payload for one student's result."""
    from apps.academics.models import Subject

    school, term = result.school, result.term
    cohort = list(
        TermResult.objects.filter(school=school, term=term).values(
            "enrolment_id",
            "percent",
            "total_obtained",
            "total_max",
            "enrolment__student__department_id",
            "enrolment__student__semester",
        )
    )
    department = [
        r
        for r in cohort
        if r["enrolment__student__department_id"] == student.department_id
        and r["enrolment__student__semester"] == student.semester
    ]
    department_ids = {r["enrolment_id"] for r in department}

    totals = subject_totals(term_marks(school, term))
    by_subject = defaultdict(dict)  # subject_id -> {enrolment_id: (percent, obtained, maximum)}
    for (enrolment_id, subject_id), (obtained, maximum) in totals.items():
        if enrolment_id in department_ids:
            by_subject[subject_id][enrolment_id] = (percent_of(obtained, maximum), obtained, maximum)

    names = dict(Subject.objects.filter(school=school, pk__in=by_subject).values_list("id", "name"))
    subjects = []
    for subject_id, rows in by_subject.items():
        mine = rows.get(result.enrolment_id)
        if mine is None:
            continue
        values = [row[0] for row in rows.values()]
        figures = summary(mine[0], values)
        top = max(rows.values(), key=lambda row: (row[0], row[1]))
        subjects.append(
            {
                "subject_id": subject_id,
                "subject": names[subject_id],
                "marks": float(mine[1]),
                "max": float(mine[2]),
                "percentage": float(mine[0]),
                "mean": round(figures["mean"], 2),
                "std_dev": round(figures["std_dev"], 2),
                "variance": round(figures["variance"], 2),
                "topper_marks": float(top[1]),
                "topper_max": float(top[2]),
                "dept_rank": figures["rank"],
                "percentile": round(figures["percentile"], 1),
            }
        )
    subjects.sort(key=lambda s: s["subject"])

    def number(value):
        return float(value) if value is not None else None

    return {
        "term": {"id": term.pk, "name": term.name},
        "stale": result.stale,
        "overall": {
            "percentage": number(result.percent),
            "total": number(result.total_obtained),
            "max_total": number(result.total_max),
            "grade": result.grade,
            "missing_papers": result.missing_papers,
            "dept_rank": result.dept_rank,
            "dept_size": result.dept_size,
            "college_rank": result.college_rank,
            "college_size": result.college_size,
            "percentile": number(result.percentile),
            "mean": number(result.mean),
            "std_dev": number(result.std_dev),
            "variance": number(result.variance),
            "z_score": number(result.z_score),
        },
        "topper": {
            "college": {
                "marks": number(result.topper_marks),
                "max": number(result.topper_max),
                "percentage": number(result.topper_percentage),
            },
            "department": _topper(department),
        },
        "subjects": subjects,
        "distribution": distribution([float(r["percent"]) for r in department], float(result.percent)),
        "feedback": result.feedback,
    }
