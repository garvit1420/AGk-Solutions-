"""Written feedback on a result, built from the numbers alone (no model).

The same inputs always give the same text, and the topper appears only as a
mark, never as a person.
"""

from decimal import Decimal

MAX_LENGTH = 1500


def _trim(number):
    """70.00 -> '70', 12.50 -> '12.5'."""
    text = f"{Decimal(str(number)):.2f}".rstrip("0").rstrip(".")
    return text or "0"


def _standing(z):
    if z == 0:
        return "You are exactly at the department average (z-score 0)."
    side = "above" if z > 0 else "below"
    return f"You are {side} the department average by {_trim(abs(z))} standard deviations (z-score)."


def build_feedback(result, subject_rows):
    """``subject_rows``: dicts with ``subject``, ``percent`` and ``below_mean_papers``
    (names of that subject's papers where the student is under the paper mean)."""
    parts = [
        f"You scored {_trim(result.total_obtained)} out of {_trim(result.total_max)} "
        f"({_trim(result.percent)}%, grade {result.grade or '-'}).",
        f"Department rank {result.dept_rank} / {result.dept_size}; "
        f"college rank {result.college_rank} / {result.college_size}; "
        f"percentile in department {float(result.percentile):.1f}.",
        f"Department mean {_trim(result.mean)}%, standard deviation {_trim(result.std_dev)}, "
        f"variance {_trim(result.variance)}. {_standing(result.z_score)}",
        f"The department topper scored {_trim(result.dept_topper_marks)} out of "
        f"{_trim(result.dept_topper_max)} marks.",
    ]
    if subject_rows:
        ordered = sorted(subject_rows, key=lambda r: (-r["percent"], r["subject"]))
        best, worst = ordered[0], ordered[-1]
        if len(ordered) > 1:
            parts.append(
                f"Strongest subject: {best['subject']} ({_trim(best['percent'])}%). "
                f"Weakest subject: {worst['subject']} ({_trim(worst['percent'])}%)."
            )
        below = [
            f"{row['subject']} ({', '.join(row['below_mean_papers'])})"
            for row in subject_rows
            if row["below_mean_papers"]
        ]
        if below:
            parts.append(f"Below the paper average in: {'; '.join(below)}.")
        else:
            parts.append("You are at or above the average in every paper.")
    if result.missing_papers:
        parts.append(
            f"Note: {result.missing_papers} paper(s) have no mark yet and are not counted."
        )
    return " ".join(parts)[:MAX_LENGTH]
