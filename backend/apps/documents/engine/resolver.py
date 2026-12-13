"""Builds one object per primary record by following declared relationships.

The relationships form a graph over the sources. Starting from the primary
source, it is walked breadth first; each relationship crossed for the first
time becomes a step of the join plan. Records are only ever connected through
those steps: never by row position, never by similar-looking column names.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from .keys import is_blank, normalise_key
from .model import (
    CALC_PREFIX,
    SYSTEM_PREFIX,
    Collection,
    Issue,
    Link,
    Provenance,
    Relationship,
    ResolvedObject,
    ResolvedValue,
    SourceTable,
    parse_ref,
)


@dataclass
class JoinStep:
    relationship: Relationship
    near_source: str
    near_column: str
    far_source: str
    far_column: str
    cardinality: str
    match: str


@dataclass
class JoinPlan:
    primary: str
    identity_column: str | None
    steps: list[JoinStep] = field(default_factory=list)
    reachable: set[str] = field(default_factory=set)
    collections: set[str] = field(default_factory=set)
    issues: list[Issue] = field(default_factory=list)


def _label(sources, source_id, column=None):
    table = sources.get(source_id)
    name = table.name if table else f"source {source_id}"
    if column is None:
        return name
    col = table.column(column) if table else None
    return f"{name} · {col.label if col else column}"


def build_plan(sources: dict[str, SourceTable], primary: str, relationships: list[Relationship],
               identity_column: str | None = None) -> JoinPlan:
    plan = JoinPlan(primary=primary, identity_column=identity_column)
    if primary not in sources:
        plan.issues.append(Issue("no_primary", "error", "Choose the primary source that lists the documents to generate."))
        return plan

    valid = []
    for rel in relationships:
        problem = None
        for side_source, side_column in ((rel.left_source, rel.left_column), (rel.right_source, rel.right_column)):
            table = sources.get(side_source)
            if table is None:
                problem = "one of its sources has been removed"
            elif table.column(side_column) is None:
                problem = f"the column “{side_column}” no longer exists in {table.name}"
        if rel.left_source == rel.right_source:
            problem = "both sides are in the same source"
        if problem:
            plan.issues.append(Issue("relationship_invalid", "error", f"A relationship cannot be used: {problem}. Edit or remove it.",
                                     relationship=rel.id))
        else:
            valid.append(rel)

    plan.reachable = {primary}
    queue = deque([primary])
    used = set()
    while queue:
        current = queue.popleft()
        if current in plan.collections:
            continue  # links onward from a collection are not followed (see README)
        for rel in valid:
            if rel.id in used:
                continue
            if rel.left_source == current:
                near, near_col, far, far_col = rel.left_source, rel.left_column, rel.right_source, rel.right_column
            elif rel.right_source == current:
                near, near_col, far, far_col = rel.right_source, rel.right_column, rel.left_source, rel.left_column
            else:
                continue
            used.add(rel.id)
            if far in plan.reachable:
                plan.issues.append(Issue(
                    "relationship_redundant", "info",
                    f"{_label(sources, near, near_col)} = {_label(sources, far, far_col)} connects sources that are "
                    "already connected, so it is not used to link records.",
                    relationship=rel.id,
                ))
                continue
            plan.steps.append(JoinStep(rel, near, near_col, far, far_col, rel.cardinality, rel.match))
            plan.reachable.add(far)
            if rel.cardinality == "many":
                plan.collections.add(far)
            queue.append(far)

    for rel in valid:
        if rel.id not in used:
            plan.issues.append(Issue(
                "relationship_unreachable", "warning",
                f"{_label(sources, rel.left_source, rel.left_column)} = {_label(sources, rel.right_source, rel.right_column)} "
                "is not connected to the primary source, so it is not used.",
                relationship=rel.id,
            ))

    if plan.identity_column is None:
        first = next((s for s in plan.steps if s.near_source == primary), None)
        plan.identity_column = first.near_column if first else None
    if plan.identity_column and sources[primary].column(plan.identity_column) is None:
        plan.issues.append(Issue("identity_invalid", "error",
                                 f"The identifying column “{plan.identity_column}” no longer exists in {sources[primary].name}."))
        plan.identity_column = None
    return plan


@dataclass
class Resolution:
    plan: JoinPlan
    objects: list[ResolvedObject]
    unmatched: list[dict]  # rows of related sources that no object used


def resolve(sources: dict[str, SourceTable], plan: JoinPlan) -> Resolution:
    primary = sources.get(plan.primary)
    if primary is None or any(i.severity == "error" and i.code in ("no_primary",) for i in plan.issues):
        return Resolution(plan, [], [])

    # One index per join step: normalised key -> records on the far side.
    indexes = []
    for step in plan.steps:
        index = defaultdict(list)
        for record in sources[step.far_source].records:
            key = normalise_key(record.get(step.far_column), step.match)
            if key is not None:
                index[key].append(record)
        indexes.append(index)

    identity_col = plan.identity_column
    identity_rows = defaultdict(list)
    if identity_col:
        for record in primary.records:
            key = normalise_key(record.get(identity_col), "normalized")
            if key is not None:
                identity_rows[key].append(record["_row"])

    used_rows = defaultdict(set)
    objects = []
    for index_no, record in enumerate(primary.records, start=1):
        identity = record.get(identity_col) if identity_col else record["_row"]
        obj = ResolvedObject(index=index_no, primary_row=record["_row"], identity=identity)
        obj.records[plan.primary] = record
        obj.links[plan.primary] = Link(plan.primary, "linked", [record["_row"]], identity)

        if identity_col:
            label = _label(sources, plan.primary, identity_col)
            key = normalise_key(identity, "normalized")
            if key is None:
                obj.blocked = True
                obj.issues.append(Issue("identity_missing", "error",
                                        f"{label} is blank in row {record['_row']}, so this record cannot be identified.",
                                        source=plan.primary, row=record["_row"]))
            elif len(identity_rows[key]) > 1:
                obj.blocked = True
                rows = ", ".join(str(r) for r in identity_rows[key])
                obj.issues.append(Issue("identity_duplicate", "error",
                                        f"{label} “{identity}” appears in rows {rows}; each record must be unique.",
                                        source=plan.primary, row=record["_row"]))

        for step, index in zip(plan.steps, indexes):
            far_name = _label(sources, step.far_source)
            near_record = obj.records.get(step.near_source)
            if near_record is None:
                obj.links[step.far_source] = Link(step.far_source, "unreachable", via=step.relationship.id)
                continue
            raw_key = near_record.get(step.near_column)
            key = normalise_key(raw_key, step.match)
            if key is None:
                obj.links[step.far_source] = Link(step.far_source, "missing", key=raw_key, via=step.relationship.id)
                obj.issues.append(Issue("link_key_blank", "warning",
                                        f"{_label(sources, step.near_source, step.near_column)} is blank, so nothing from {far_name} can be linked.",
                                        source=step.near_source, row=near_record.get("_row")))
                continue
            matches = index.get(key, [])
            rows = [m["_row"] for m in matches]
            used_rows[step.far_source].update(rows)
            if step.cardinality == "many":
                obj.links[step.far_source] = Link(step.far_source, "collection", rows, raw_key, step.relationship.id)
                obj.collections[step.far_source] = Collection(step.far_source, list(matches))
            elif not matches:
                obj.links[step.far_source] = Link(step.far_source, "missing", key=raw_key, via=step.relationship.id)
                obj.issues.append(Issue("link_missing", "warning",
                                        f"No record in {far_name} has {_label(sources, step.far_source, step.far_column).split(' · ')[-1]} = “{raw_key}”.",
                                        source=step.far_source))
            elif len(matches) > 1:
                obj.links[step.far_source] = Link(step.far_source, "ambiguous", rows, raw_key, step.relationship.id)
                obj.blocked = True
                obj.issues.append(Issue("link_ambiguous", "error",
                                        f"{len(matches)} records in {far_name} (rows {', '.join(map(str, rows))}) match “{raw_key}”; "
                                        "exactly one was expected, so none was used.",
                                        source=step.far_source))
            else:
                obj.links[step.far_source] = Link(step.far_source, "linked", rows, raw_key, step.relationship.id)
                obj.records[step.far_source] = matches[0]
        if any(i.code in ("identity_missing", "identity_duplicate") for i in obj.issues):
            # Which student owns the linked records is unclear when the identifier is
            # blank or shared, so nothing is attached; the rows still count as claimed.
            for far, link in list(obj.links.items()):
                if far != plan.primary:
                    obj.links[far] = Link(far, "unreachable", via=link.via)
            obj.records = {plan.primary: record}
            obj.collections = {}
        objects.append(obj)

    unmatched = []
    for step in plan.steps:
        table = sources[step.far_source]
        rows = [r["_row"] for r in table.records if r["_row"] not in used_rows[step.far_source]]
        if rows:
            unmatched.append({"source": step.far_source, "column": step.far_column, "rows": rows[:200], "count": len(rows)})
    return Resolution(plan, objects, unmatched)


def lookup(obj: ResolvedObject, ref: str, sources: dict[str, SourceTable], plan: JoinPlan) -> ResolvedValue:
    """The value of an attribute reference for one object."""
    parsed = parse_ref(ref)
    if parsed is None:
        return ResolvedValue(None, "invalid", note="This binding is not valid.")
    namespace, key = parsed
    if namespace == CALC_PREFIX:
        return obj.computed.get(key) or ResolvedValue(None, "invalid", note="The computed field no longer exists.")
    if namespace == SYSTEM_PREFIX:
        return ResolvedValue(None, "invalid", note="System values are filled in when the document is rendered.")

    table = sources.get(namespace)
    if table is None:
        return ResolvedValue(None, "invalid", note="The source this field came from has been removed.")
    column = table.column(key)
    if column is None:
        return ResolvedValue(None, "invalid", note=f"The column “{key}” no longer exists in {table.name}.")
    if namespace not in plan.reachable:
        return ResolvedValue(None, "missing", note=f"{table.name} is not connected to the primary source.")

    if namespace in plan.collections:
        coll = obj.collections.get(namespace)
        items = coll.records if coll else []
        return ResolvedValue(
            [r.get(key) for r in items],
            "ok",
            [Provenance(namespace, r["_row"], key) for r in items],
            note="collection",
        )

    link = obj.links.get(namespace)
    if link is None or link.status in ("missing", "unreachable"):
        reason = "no matching record" if link and link.status == "missing" else "the record it links through is missing"
        return ResolvedValue(None, "missing", note=f"{table.name}: {reason}.")
    if link.status == "ambiguous":
        return ResolvedValue(None, "ambiguous", note=f"{table.name}: several records match.")
    record = obj.records[namespace]
    value = record.get(key)
    prov = [Provenance(namespace, record.get("_row"), key)]
    if is_blank(value):
        return ResolvedValue(None, "empty", prov, note=f"{column.label} is blank in {table.name} row {record.get('_row')}.")
    return ResolvedValue(value, "ok", prov)
