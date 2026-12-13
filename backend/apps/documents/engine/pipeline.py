"""Orchestrates the stages: plan -> resolve -> compute -> render -> review."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .checks import check_configuration, mapping_completeness
from .computed import Evaluator, assign_ranks, dependency_order
from .model import ComputedField, Issue, Relationship, SourceTable, parse_ref
from .render import Renderer, format_value
from .resolver import JoinPlan, build_plan, lookup, resolve
from .review import ReviewContext, ReviewOutcome, run_review

DOCUMENT_STATES = ("ready", "needs_review", "incomplete", "blocked")


@dataclass
class PipelineSpec:
    sources: dict[str, SourceTable]
    primary: str | None
    relationships: list[Relationship]
    computed: list[ComputedField]
    template: dict
    identity_column: str | None = None
    title_ref: str | None = None
    grade_bands: list = field(default_factory=list)  # (min percent, grade)
    pass_percent: Decimal = Decimal("33")
    today: date = field(default_factory=date.today)
    project_kind: str = ""


@dataclass
class Draft:
    index: int
    identity: object
    primary_row: int
    title: str
    status: str
    values: dict
    issues: list[Issue]
    attributes: dict
    links: dict
    findings: list = field(default_factory=list)


@dataclass
class PipelineResult:
    config_issues: list[Issue]
    plan: JoinPlan
    completeness: dict
    drafts: list[Draft] = field(default_factory=list)
    unmatched: list[dict] = field(default_factory=list)
    review: ReviewOutcome | None = None
    generated: bool = False

    @property
    def can_generate(self):
        return not any(i.severity == "error" for i in self.config_issues)

    def summary(self):
        counts = {state: 0 for state in DOCUMENT_STATES}
        for draft in self.drafts:
            counts[draft.status] += 1
        return {"total": len(self.drafts), **counts}


def _status(draft_issues, blocked, findings):
    if blocked or any(f.severity == "blocker" for f in findings):
        return "blocked"
    if any(i.severity == "error" for i in draft_issues):
        return "incomplete"
    if any(i.severity == "warning" for i in draft_issues) or findings:
        return "needs_review"
    return "ready"


def _pick_title_ref(spec: PipelineSpec):
    if spec.title_ref:
        return spec.title_ref
    primary = spec.sources.get(spec.primary or "")
    if primary is None:
        return None
    for column in primary.columns:
        if "name" in column.label.casefold() and "father" not in column.label.casefold() \
                and "mother" not in column.label.casefold() and "guardian" not in column.label.casefold():
            return f"{primary.id}.{column.key}"
    return None


def run_pipeline(spec: PipelineSpec, reviewers=(), *, dry_run=False, preview_index=None) -> PipelineResult:
    """Checks the configuration and, unless ``dry_run``, builds every draft.

    Generation does not start while a configuration error is outstanding: a
    batch built on a broken configuration would be wrong in every document.
    ``preview_index`` renders that one object for the builder's live preview,
    even with configuration errors (they show as missing values), and is
    never stored or reviewed.
    """
    plan = build_plan(spec.sources, spec.primary or "", spec.relationships, spec.identity_column)
    config_issues = check_configuration(spec.sources, plan, spec.computed, spec.template)
    completeness = mapping_completeness(spec.sources, plan, spec.computed, spec.template)
    result = PipelineResult(config_issues, plan, completeness)

    resolution = resolve(spec.sources, plan)
    result.unmatched = resolution.unmatched
    objects = resolution.objects
    if dry_run:
        # Matching statistics only: enough for the relationship builder.
        result.drafts = [Draft(o.index, o.identity, o.primary_row, "", _status(o.issues, o.blocked, []), {}, o.issues, {},
                               {k: v.as_dict() for k, v in o.links.items()}) for o in objects]
        return result
    if not result.can_generate and preview_index is None:
        return result

    def look(obj, ref):
        return lookup(obj, ref, spec.sources, plan)

    evaluator = Evaluator(look, spec.grade_bands, spec.pass_percent)
    ordered, _ = dependency_order(spec.computed)
    for fld in ordered:
        if fld.op == "rank":
            assign_ranks(objects, fld, look)
            continue
        for obj in objects:
            obj.computed[fld.id] = evaluator.evaluate(obj, fld)

    renderer = Renderer(look, spec.sources, spec.today, len(objects))
    if preview_index is not None:
        objects = [o for o in objects if o.index == preview_index]
    title_ref = _pick_title_ref(spec)
    attributes_by_object = {}
    for obj in objects:
        values, issues, attributes = renderer.render(obj, spec.template)
        attributes_by_object[obj.index] = attributes
        title = ""
        if title_ref:
            resolved = renderer.value(obj, title_ref)
            title = format_value(resolved.value) if resolved.ok else ""
        result.drafts.append(Draft(
            index=obj.index,
            identity=format_value(obj.identity) if obj.identity is not None else "",
            primary_row=obj.primary_row,
            title=title or f"Record {obj.index}",
            status="",
            values=values,
            issues=obj.issues + issues,
            attributes=attributes,
            links={k: v.as_dict() for k, v in obj.links.items()},
        ))

    if preview_index is not None:
        for draft in result.drafts:
            draft.status = _status(draft.issues, False, [])
        return result

    context = ReviewContext(spec.project_kind, spec.sources, spec.relationships, plan, objects,
                            attributes_by_object, resolution.unmatched)
    result.review = run_review(context, reviewers)
    by_index = {}
    for finding in result.review.findings:
        if finding.object_index is not None:
            by_index.setdefault(finding.object_index, []).append(finding)
    blocked = {o.index: o.blocked for o in objects}
    for draft in result.drafts:
        draft.findings = by_index.get(draft.index, [])
        draft.status = _status(draft.issues, blocked[draft.index], draft.findings)
    result.generated = True
    return result


def attribute_label(ref, sources, computed):
    parsed = parse_ref(ref)
    if not parsed:
        return ref
    ns, key = parsed
    if ns == "calc":
        fld = next((c for c in computed if c.id == key), None)
        return fld.label if fld else key
    if ns == "sys":
        return key
    table = sources.get(ns)
    col = table.column(key) if table else None
    return f"{table.name} · {col.label}" if table and col else ref
