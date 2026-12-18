"""The student's semester sheet, built only from results they are allowed to see.

A semester can hold more than one term (a supplementary exam), so each subject
shows its latest graded sitting.
"""

from datetime import timedelta
from decimal import Decimal

from apps.academics.models import AssessmentComponent
from apps.core.settings_registry import load_settings
from apps.exams.models import MarkEntry

from ..models import SubjectResult, TermResult
from . import grading, history, stats
from .compute import _grading


def _semester(result):
    return result.enrolment.section.class_level.number


def _group(results):
    """{semester: [TermResult, ...]} oldest first."""
    grouped = {}
    ordered = results.select_related(
        "enrolment__section__class_level", "term__exam_scheme__academic_year"
    ).order_by("term__exam_scheme__academic_year__start_date", "term__sequence")
    for result in ordered:
        grouped.setdefault(_semester(result), []).append(result)
    return grouped


def _published(terms):
    return all(r.status == TermResult.Status.PUBLISHED for r in terms)


def _number(value):
    return float(value) if value is not None else None


def _shown(rows):
    """One row per subject: the latest graded sitting, else the latest sitting."""
    shown = {}
    for row in rows:
        old = shown.get(row.subject_id)
        if old is None or row.status != grading.INCOMPLETE or old.status == grading.INCOMPLETE:
            shown[row.subject_id] = row
    return sorted(shown.values(), key=lambda r: (r.subject.display_order, r.subject.name))


def _rows(terms):
    return (
        SubjectResult.objects.filter(term_result__in=[r.pk for r in terms])
        .select_related("subject")
        .order_by(*history.ORDER)
    )


def _papers(rows, terms):
    """The mark in each paper, as columns and as {subject result: {paper: mark}}."""
    term_of = {r.pk: (r.enrolment_id, r.term_id) for r in terms}
    wanted = {(*term_of[r.term_result_id], r.subject_id): r.pk for r in rows}
    marks = (
        MarkEntry.objects.filter(
            enrolment_id__in=[enrolment for enrolment, _ in term_of.values()],
            exam__component__term_id__in=[term for _, term in term_of.values()],
            exam__component__counts_toward_total=True,
        )
        .select_related("exam__component")
        .order_by("exam__component__sequence")
    )
    columns, found = {}, {}
    for mark in marks:
        component = mark.exam.component
        row = wanted.get((mark.enrolment_id, component.term_id, mark.exam.subject_id))
        if row is None:
            continue
        columns.setdefault(component.name, (component.sequence, float(component.max_marks)))
        found.setdefault(row, {})[component.name] = "AB" if mark.is_absent else _number(mark.marks_obtained)
    # A paper nobody has marked yet still gets its column, with a dash in it.
    for exam_term, name, sequence, maximum in AssessmentComponent.objects.filter(
        term_id__in=[term for _, term in term_of.values()], counts_toward_total=True, is_practical=False
    ).values_list("term_id", "name", "sequence", "max_marks"):
        columns.setdefault(name, (sequence, float(maximum)))
    ordered = sorted(columns.items(), key=lambda item: item[1][0])
    return [{"name": name, "max": maximum} for name, (_, maximum) in ordered], found


def _expected(rows, terms):
    """{subject result: (grade, grade point)} on the marks entered so far.

    Only for a result that is still missing papers and is not published. It is
    shown beside the table and never stored, so ranks, SGPA and the printed
    marksheet do not see it.
    """
    drafts = {r.pk: r for r in terms if r.status != TermResult.Status.PUBLISHED}
    found, graders = {}, {}
    for row in rows:
        result = drafts.get(row.term_result_id)
        if result is None or row.status != grading.INCOMPLETE:
            continue
        if row.marks_obtained is None or not row.marks_max:
            continue
        if result.term_id not in graders:
            scheme = result.term.exam_scheme
            graders[result.term_id] = _grading(result.school, scheme, load_settings(result.school))
        grade_for, _, rules = graders[result.term_id]
        grade = grade_for(stats.percent_of(row.marks_obtained, row.marks_max))
        found[row.pk] = (grade, _number(rules["points"].get(grade)))
    return found


def _summary(rows, count_backlogs):
    triples = [(r.credits, r.grade_point, r.status) for r in rows]
    statuses = {r.status for r in rows}
    if grading.BACKLOG in statuses:
        status = grading.BACKLOG
    elif grading.INCOMPLETE in statuses or not rows:
        status = grading.INCOMPLETE
    else:
        status = grading.PASS
    sgpa = None if grading.INCOMPLETE in statuses else grading.grade_point_average(triples, count_backlogs)
    return status, sgpa


def semesters(results, count_backlogs=True):
    out = []
    for number, terms in sorted(_group(results).items()):
        status, sgpa = _summary(_shown(_rows(terms)), count_backlogs)
        out.append(
            {"semester": number, "status": status, "sgpa": _number(sgpa), "published": _published(terms)}
        )
    return out


def default_semester(grouped):
    """The newest published semester, or the newest visible one."""
    published = [n for n, terms in grouped.items() if _published(terms)]
    return max(published or grouped, default=None)


def tabulation(results, number=None, count_backlogs=True, window_days=0):
    grouped = _group(results)
    number = number if number is not None else default_semester(grouped)
    terms = grouped.get(number)
    if not terms:
        return None
    rows = _shown(_rows(terms))
    status, sgpa = _summary(rows, count_backlogs)
    papers, paper_marks = _papers(rows, terms)
    expected = _expected(rows, terms)
    open_until = {
        r.pk: r.published_at + timedelta(days=window_days)
        for r in terms
        if r.status == TermResult.Status.PUBLISHED and r.published_at
    }

    # Everything up to and including this semester.
    so_far = [r.pk for n, group in grouped.items() if n <= number for r in group]
    past = history.rows_for(so_far)
    names = {
        r.subject_id: r.subject
        for r in SubjectResult.objects.filter(term_result__in=so_far).select_related("subject")
    }
    backlogs = [
        {
            "subject_id": row["subject_id"],
            "code": names[row["subject_id"]].code,
            "subject": names[row["subject_id"]].name,
            "semester": row["term_result__enrolment__section__class_level__number"],
            "attempts": row["attempt"],
        }
        for row in grading.latest_attempts(past).values()
        if row["status"] == grading.BACKLOG
    ]
    backlogs.sort(key=lambda b: (b["semester"], b["subject"]))

    return {
        "semester": number,
        "published": _published(terms),
        "stale": any(r.stale for r in terms),
        "status": status,
        "sgpa": _number(sgpa),
        "cgpa": _number(grading.cumulative(past, count_backlogs)),
        "credits_total": float(sum((r.credits for r in rows), Decimal("0"))),
        "credits_earned": float(sum((r.credits for r in rows if r.status == grading.PASS), Decimal("0"))),
        "papers": papers,
        "subjects": [
            {
                "id": r.pk,
                "subject_id": r.subject_id,
                "code": r.subject.code,
                "subject": r.subject.name,
                "internal": _number(r.internal),
                "external": _number(r.external),
                "practical": _number(r.practical),
                "papers": paper_marks.get(r.pk, {}),
                "total": _number(r.marks_obtained),
                "max": _number(r.marks_max),
                "grade": r.grade,
                "expected_grade": expected.get(r.pk, ("", None))[0],
                "expected_grade_point": expected.get(r.pk, ("", None))[1],
                "grade_point": _number(r.grade_point),
                "credits": float(r.credits),
                "status": r.status,
                "attempt": r.attempt,
                "query_open_until": open_until.get(r.term_result_id),
            }
            for r in rows
        ],
        "backlogs": backlogs,
    }
