"""Pass/backlog rules and grade point averages. No database access here."""

from decimal import ROUND_HALF_UP, Decimal

from ..models import SubjectResult

PARTS = ("internal", "external", "practical")
PASS, BACKLOG, INCOMPLETE = (
    SubjectResult.Result.PASS,
    SubjectResult.Result.BACKLOG,
    SubjectResult.Result.INCOMPLETE,
)


def subject_status(parts, missing, percent, component_min, total_min):
    """``parts`` is {part: (obtained, maximum)} of the marks entered."""
    if missing:
        return INCOMPLETE
    for part, (obtained, maximum) in parts.items():
        if maximum and obtained * 100 < Decimal(str(component_min[part])) * maximum:
            return BACKLOG
    return PASS if percent >= total_min else BACKLOG


def grade_point_average(rows, count_backlogs=True):
    """sum(credits * grade point) / sum(credits) over ``rows`` of (credits, gp, status).

    None when nothing can be averaged, or a counted subject has no grade point.
    """
    counted = [
        (credits, gp)
        for credits, gp, status in rows
        if status == PASS or (status == BACKLOG and count_backlogs)
    ]
    weight = sum((credits for credits, _ in counted), Decimal("0"))
    if not weight or any(gp is None for _, gp in counted):
        return None
    total = sum(credits * gp for credits, gp in counted)
    return (total / weight).quantize(Decimal("0.01"), ROUND_HALF_UP)


def latest_attempts(rows):
    """The newest graded row per subject. ``rows`` are oldest first and carry
    ``subject_id`` and ``status``; an incomplete sitting replaces nothing."""
    latest = {}
    for row in rows:
        if row["status"] != INCOMPLETE:
            latest[row["subject_id"]] = row
    return latest


def cumulative(rows, count_backlogs=True):
    return grade_point_average(
        [(r["credits"], r["grade_point"], r["status"]) for r in latest_attempts(rows).values()],
        count_backlogs,
    )
