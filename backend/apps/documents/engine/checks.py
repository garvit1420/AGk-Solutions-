"""Configuration checks run before any document is generated.

These are generation safeguards, not discrepancy detection: they make sure the
configuration can produce correct documents at all (a primary source is set,
every required field is connected to information that exists, computations
have valid inputs). An error here stops generation, with a message that says
what to fix.
"""

from __future__ import annotations

from .computed import OPS, dependency_order
from .model import CALC_PREFIX, SYSTEM_ATTRIBUTES, SYSTEM_PREFIX, ComputedField, Issue, SourceTable, parse_ref
from .render import TOKEN, bound_refs, element_label, is_required, table_cells
from .resolver import JoinPlan
from .template import all_elements


def check_ref(ref, sources: dict[str, SourceTable], plan: JoinPlan, computed_ids, *, allow_collection=False):
    """None if the reference can be resolved, else a short reason."""
    parsed = parse_ref(ref)
    if parsed is None:
        return "the binding is not valid"
    namespace, key = parsed
    if namespace == SYSTEM_PREFIX:
        return None if key in SYSTEM_ATTRIBUTES else f"unknown system value “{key}”"
    if namespace == CALC_PREFIX:
        return None if key in computed_ids else "its computed field was deleted"
    table = sources.get(namespace)
    if table is None:
        return "its source was removed"
    if table.column(key) is None:
        return f"the column “{key}” no longer exists in {table.name}"
    if namespace not in plan.reachable:
        return f"{table.name} is not connected to the primary source"
    if namespace in plan.collections and not allow_collection:
        return f"{table.name} has several records per document; show it in a table instead"
    return None


def check_configuration(sources, plan: JoinPlan, computed: list[ComputedField], template: dict):
    issues = list(plan.issues)
    elements = all_elements(template)
    if not elements:
        issues.append(Issue("template_empty", "error", "The template has no elements yet."))
    if not sources:
        issues.append(Issue("no_sources", "error", "Add at least one information source."))

    computed_ids = {c.id for c in computed}
    _, cyclic = dependency_order(computed)
    for field in computed:
        label = field.label or field.id
        if field.id in cyclic:
            issues.append(Issue("computed_cycle", "error", f"{label} depends on itself through other computed fields."))
        if field.op not in OPS:
            issues.append(Issue("computed_invalid", "error", f"{label}: unknown computation “{field.op}”."))
            continue
        if field.op == "count":
            source = str(field.params.get("source") or "")
            if source not in plan.collections:
                issues.append(Issue("computed_invalid", "error",
                                    f"{label}: choose a source linked with “many records per document”."))
            continue
        if not field.inputs:
            issues.append(Issue("computed_invalid", "error", f"{label}: choose the values it is computed from."))
        for ref in field.inputs + ([field.params["max_ref"]] if field.params.get("max_ref") else []):
            reason = check_ref(ref, sources, plan, computed_ids, allow_collection=field.op in ("sum", "average", "percent", "grade", "result"))
            if reason:
                issues.append(Issue("computed_invalid", "error", f"{label}: {reason}."))
        if field.op in ("percent",) and not (field.params.get("max") or field.params.get("max_ref")):
            issues.append(Issue("computed_invalid", "error", f"{label}: set the maximum marks."))

    for element in elements:
        if element.get("hidden"):
            continue
        label = element_label(element)
        eid = element.get("id")
        role = element.get("role", "static")
        if element.get("type") == "table":
            table = element.get("table") or {}
            if table.get("mode") == "repeat":
                coll = table.get("collection") or {}
                source = str(coll.get("source") or "")
                if source not in sources:
                    issues.append(Issue("table_unbound", "error", f"{label}: choose the source its rows come from.", element=eid))
                    continue
                if coll.get("scope") != "all" and source not in plan.collections:
                    issues.append(Issue("table_unlinked", "error",
                                        f"{label}: link {sources[source].name} to the primary source with “many records per document”, "
                                        "or show all of its rows on every document.", element=eid))
                for col in table.get("columns", []):
                    if col.get("bind") and sources[source].column(col["bind"]) is None:
                        issues.append(Issue("binding_broken", "error",
                                            f"{label}: the column “{col['bind']}” no longer exists in {sources[source].name}.", element=eid))
                continue
            unbound = 0
            for _, _, cell in table_cells(element):
                if not cell.get("bind"):
                    unbound += cell.get("required", True)
                    continue
                reason = check_ref(cell["bind"], sources, plan, computed_ids)
                if reason:
                    issues.append(Issue("binding_broken", "error", f"{label}: {reason}.", element=eid))
            if unbound:
                issues.append(Issue("unbound", "error",
                                    f"{label}: {unbound} cell{'s are' if unbound != 1 else ' is'} not connected to any information yet.",
                                    element=eid))
            continue

        if role not in ("variable", "computed"):
            continue
        tokens = element.get("tokens") or {}
        if tokens and TOKEN.search(element.get("text") or ""):
            for name in TOKEN.findall(element.get("text") or ""):
                ref = tokens.get(name.strip())
                if not ref:
                    issues.append(Issue("unbound", "error" if is_required(element) else "warning",
                                        f"{label}: “{name}” is not connected to any information.", element=eid))
                    continue
                reason = check_ref(ref, sources, plan, computed_ids)
                if reason:
                    issues.append(Issue("binding_broken", "error", f"{label}: {reason}.", element=eid))
            continue
        ref = element.get("bind")
        if not ref:
            issues.append(Issue("unbound", "error" if is_required(element) else "warning",
                                f"{label} is not connected to any information yet.", element=eid))
            continue
        if role == "computed" and not ref.startswith(CALC_PREFIX + "."):
            issues.append(Issue("binding_broken", "error", f"{label}: choose a computed field.", element=eid))
            continue
        reason = check_ref(ref, sources, plan, computed_ids)
        if reason:
            issues.append(Issue("binding_broken", "error", f"{label}: {reason}.", element=eid))
    return issues


def mapping_completeness(sources, plan, computed, template):
    """How many fields that need information are connected to some."""
    computed_ids = {c.id for c in computed}
    rows = []
    for element in all_elements(template):
        if element.get("hidden"):
            continue
        role = element.get("role", "static")
        is_table = element.get("type") == "table"
        if not is_table and role not in ("variable", "computed"):
            continue
        if is_table:
            table = element.get("table") or {}
            if table.get("mode") == "repeat":
                source = str((table.get("collection") or {}).get("source") or "")
                state = "bound" if source in sources else "unbound"
                rows.append({"id": element["id"], "name": element_label(element), "state": state, "required": True})
                continue
            cells = list(table_cells(element))
            if not cells:
                continue
            refs = [c["bind"] for _, _, c in cells if c.get("bind")]
            if len(refs) < len(cells):
                refs = []
        else:
            refs = bound_refs(element)
            tokens = element.get("tokens") or {}
            if tokens and TOKEN.search(element.get("text") or ""):
                if any(not tokens.get(n.strip()) for n in TOKEN.findall(element.get("text") or "")):
                    refs = []
        if not refs:
            state = "unbound"
        elif any(check_ref(r, sources, plan, computed_ids) for r in refs):
            state = "broken"
        else:
            state = "bound"
        rows.append({"id": element["id"], "name": element_label(element), "state": state,
                     "required": is_required(element) or is_table})
    bound = sum(1 for r in rows if r["state"] == "bound")
    return {"total": len(rows), "bound": bound, "elements": rows}
