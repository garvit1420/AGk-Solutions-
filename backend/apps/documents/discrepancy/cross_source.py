"""Two linked sources disagreeing about the same fact for the same document.

Only compares columns whose label matches outright once normalised (e.g.
"Name" in both sources, or "Name" vs "name") — never a fuzzy semantic guess,
so nothing here is fabricated: either the labels agree, or the pair is left
alone.
"""

from __future__ import annotations

import re

from ..engine.keys import is_blank, normalise_key
from ..engine.review import Evidence, Finding


def _norm_label(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.casefold())


class CrossSourceReviewer:
    name = "cross_source"

    def review(self, context) -> list[Finding]:
        findings = []
        for step in context.plan.steps:
            if step.cardinality != "one":
                continue  # a collection has many values; "disagreement" has no single meaning
            near = context.sources.get(step.near_source)
            far = context.sources.get(step.far_source)
            if near is None or far is None:
                continue
            pairs = self._matching_columns(near, far, step.near_column, step.far_column)
            for near_col, far_col in pairs:
                findings.extend(self._compare(context, step, near, far, near_col, far_col))
        return findings

    @staticmethod
    def _matching_columns(near, far, near_key_col, far_key_col):
        far_by_label = {_norm_label(c.label): c for c in far.columns if c.kind != "image"}
        pairs = []
        for col in near.columns:
            if col.key == near_key_col or col.kind == "image":
                continue
            match = far_by_label.get(_norm_label(col.label))
            if match and match.key != far_key_col:
                pairs.append((col.key, match.key))
        return pairs

    @staticmethod
    def _compare(context, step, near, far, near_col, far_col):
        mismatches = []
        for obj in context.objects:
            link = obj.links.get(step.far_source)
            if link is None or link.status != "linked":
                continue
            near_record = obj.records.get(step.near_source)
            far_record = obj.records.get(step.far_source)
            if near_record is None or far_record is None:
                continue
            a, b = near_record.get(near_col), far_record.get(far_col)
            if is_blank(a) or is_blank(b):
                continue
            if normalise_key(a) != normalise_key(b):
                mismatches.append((obj.index, near_record.get("_row"), far_record.get("_row"), a, b))
        if not mismatches:
            return []
        label = near.column(near_col).label
        findings = []
        for obj_index, near_row, far_row, a, b in mismatches[:50]:
            findings.append(Finding(
                "cross_source_mismatch", "warning",
                f"{label}: {near.name} says “{a}”, {far.name} says “{b}”, for the same document.",
                object_index=obj_index, attribute=f"{near.id}.{near_col}",
                evidence=[Evidence(near.id, near_row, near_col, a), Evidence(far.id, far_row, far_col, b)],
            ))
        return findings
