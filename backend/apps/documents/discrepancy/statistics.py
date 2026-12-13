"""Statistical outliers: a value far from the rest of the batch for the same
field, found with Z-score (or an IQR fence for a skewed spread) — the
threshold is a generic statistical convention, not a typed-in business rule,
and it calibrates off the batch itself.

This is the one place "lightweight ML" was considered and left out: at the
batch sizes this system deals with (tens to low thousands of documents),
plain order statistics are exact, explainable and cheap — a trained model
would add a dependency and lose explainability for no real gain.
"""

from __future__ import annotations

import re
import statistics as stats
from collections import defaultdict

from ..engine.review import Evidence, Finding

MIN_SAMPLE = 8
NUMBER_TEXT = re.compile(r"^-?\d+(\.\d+)?$")


def _to_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str) and NUMBER_TEXT.match(value.strip()):
        return float(value.strip())
    return None


class StatisticalOutlierReviewer:
    name = "statistical_outlier"

    def review(self, context) -> list[Finding]:
        by_ref = defaultdict(list)  # ref -> [(object_index, number, provenance)]
        for obj_index, attrs in context.attributes.items():
            for ref, a in attrs.items():
                if a.get("status") != "ok":
                    continue
                number = _to_number(a.get("value"))
                if number is not None:
                    by_ref[ref].append((obj_index, number, a.get("provenance") or []))

        findings = []
        for ref, rows in by_ref.items():
            if len(rows) < MIN_SAMPLE:
                continue
            values = [n for _, n, _ in rows]
            findings.extend(self._flag(ref, rows, values))
        return findings

    @staticmethod
    def _flag(ref, rows, values):
        mean = stats.fmean(values)
        spread = stats.pstdev(values)
        sorted_values = sorted(values)
        q1 = sorted_values[len(sorted_values) // 4]
        q3 = sorted_values[(3 * len(sorted_values)) // 4]
        iqr = q3 - q1
        findings = []
        for obj_index, value, provenance in rows:
            flagged, why = False, ""
            if spread > 0:
                z = (value - mean) / spread
                if abs(z) > 2.5:
                    flagged, why = True, f"{abs(z):.1f}x the usual spread from the batch average ({mean:.2f})"
            if not flagged and iqr > 0 and (value < q1 - 1.5 * iqr or value > q3 + 1.5 * iqr):
                flagged, why = True, f"outside the usual range (most values fall between {q1:.2f} and {q3:.2f})"
            if not flagged:
                continue
            ev = [Evidence(p["source"], p["row"], p["column"], value) for p in provenance[:1]]
            findings.append(Finding(
                "statistical_outlier", "info",
                f"{value:g} is {why}.",
                object_index=obj_index, attribute=ref, evidence=ev,
            ))
        return findings
