"""Structural consistency: duplicate keys and mixed formats within one source.

Both checks are batch-wide (``object_index=None``) — they are about the
source itself, not any one document — and both work straight off the data
with no configuration.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ..engine.keys import normalise_key
from ..engine.review import Evidence, Finding

DATE_PATTERNS = [
    ("YYYY-MM-DD", re.compile(r"^\d{4}-\d{2}-\d{2}$")),
    ("DD/MM/YYYY", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")),
    ("DD-MM-YYYY", re.compile(r"^\d{1,2}-\d{1,2}-\d{4}$")),
    ("DD.MM.YYYY", re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$")),
]


class StructuralReviewer:
    name = "structural"

    def review(self, context) -> list[Finding]:
        findings = []
        for step in context.plan.steps:
            if step.cardinality != "one":
                continue  # a "many" column is expected to repeat; not a duplicate key
            far = context.sources.get(step.far_source)
            if far is None:
                continue
            findings.extend(self._duplicate_key(far, step.far_column))
        for sid, table in context.sources.items():
            for column in table.columns:
                if column.kind != "text":
                    continue
                findings.extend(self._mixed_format(sid, table, column))
        return findings

    @staticmethod
    def _duplicate_key(table, column_key):
        seen = defaultdict(list)
        for record in table.records:
            key = normalise_key(record.get(column_key))
            if key is not None:
                seen[key].append(record.get("_row"))
        dupes = {k: rows for k, rows in seen.items() if len(rows) > 1}
        if not dupes:
            return []
        col = table.column(column_key)
        sample_key, sample_rows = next(iter(dupes.items()))
        return [Finding(
            "structural_duplicate_key", "warning",
            f"{table.name} · {col.label if col else column_key} has {len(dupes)} value(s) repeated across rows "
            f"(e.g. rows {', '.join(map(str, sample_rows[:5]))}); matching by it may attach the wrong record to some documents.",
            attribute=f"{table.id}.{column_key}",
            evidence=[Evidence(table.id, r, column_key, None) for r in sample_rows[:5]],
        )]

    @staticmethod
    def _mixed_format(sid, table, column):
        values = [(r.get("_row"), str(r[column.key]).strip()) for r in table.records if r.get(column.key) not in (None, "")]
        tagged = defaultdict(list)
        for row, text in values:
            for label, pattern in DATE_PATTERNS:
                if pattern.match(text):
                    tagged[label].append((row, text))
                    break
        used = {label: rows for label, rows in tagged.items() if len(rows) >= 2}
        if len(used) < 2:
            return []
        parts = ", ".join(f"{label} ({len(rows)})" for label, rows in used.items())
        sample_label, sample_rows = next(iter(used.items()))
        return [Finding(
            "structural_mixed_format", "warning",
            f"{table.name} · {column.label} mixes more than one date format: {parts}. One of them is probably wrong.",
            attribute=f"{sid}.{column.key}",
            evidence=[Evidence(sid, r, column.key, v) for r, v in sample_rows[:3]],
        )]
