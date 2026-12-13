"""Relationship health: a link that matches far fewer records than the
batch's other links usually means a key-format mismatch (e.g. leading
zeros, or roll numbers stored as "CS-101" on one side and "101" on the
other) rather than genuinely missing data.

Batch-wide findings only — this is about the relationship, not any one
document.
"""

from __future__ import annotations

from ..engine.review import Finding


class RelationshipHealthReviewer:
    name = "relationship_health"

    def review(self, context) -> list[Finding]:
        if not context.objects or len(context.plan.steps) < 1:
            return []
        rates = []
        for step in context.plan.steps:
            total = len(context.objects)
            if total == 0:
                continue
            if step.cardinality == "many":
                linked = sum(1 for o in context.objects if o.collections.get(step.far_source) and o.collections[step.far_source].records)
            else:
                linked = sum(1 for o in context.objects if o.links.get(step.far_source) and o.links[step.far_source].status == "linked")
            rates.append((step, linked / total))
        if not rates:
            return []
        best = max(r for _, r in rates)
        findings = []
        for step, rate in rates:
            is_outlier = (len(rates) > 1 and best - rate > 0.2 and rate < 0.9) or (len(rates) == 1 and rate < 0.85)
            if not is_outlier:
                continue
            far = context.sources.get(step.far_source)
            near = context.sources.get(step.near_source)
            findings.append(Finding(
                "relationship_low_match", "warning",
                f"{near.name if near else step.near_source} = {far.name if far else step.far_source} "
                f"matched only {rate:.0%} of records"
                + (f", while other links in this batch matched {best:.0%}" if len(rates) > 1 else "")
                + " — check whether the two columns store the identifier in the same format (e.g. leading zeros, prefixes).",
                attribute=f"{step.near_source}.{step.near_column}",
            ))
        return findings
