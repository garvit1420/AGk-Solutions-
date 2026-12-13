"""A student's subject rows across terms, oldest first."""

from ..models import SubjectResult

ORDER = ("term_result__term__exam_scheme__academic_year__start_date", "term_result__term__sequence", "pk")


def rows_for(results):
    """Plain dicts for the subject rows of the given TermResult queryset or ids."""
    rows = (
        SubjectResult.objects.filter(term_result__in=results)
        .order_by(*ORDER)
        .values(
            "pk", "subject_id", "status", "grade_point", "credits", "attempt",
            "term_result_id", "term_result__term_id", "term_result__enrolment__student_id",
            "term_result__enrolment__section__class_level__number",
            "term_result__term__exam_scheme__academic_year__start_date",
            "term_result__term__sequence",
        )
    )
    return list(rows)


def when(row):
    return (
        row["term_result__term__exam_scheme__academic_year__start_date"],
        row["term_result__term__sequence"],
    )
