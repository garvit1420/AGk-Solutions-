"""Template field resolution: turns one resolved object into a document draft.

The template is the JSON the visual builder edits. This module reads only the
behavioural parts of it (role, binding, table rows and columns); position and
styling are the renderer's concern, so restyling a template never touches the
information model.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

from .keys import is_blank
from .model import SYSTEM_PREFIX, Issue, ResolvedObject, ResolvedValue, parse_ref
from .template import all_elements

TOKEN = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def element_label(element):
    if element.get("name"):
        return element["name"]
    kind = element.get("type", "element")
    return f"{kind.capitalize()} element"


def is_required(element):
    if element.get("role") in ("variable", "computed"):
        return element.get("required", True)
    return False


def bound_refs(element):
    """Every attribute reference an element depends on."""
    refs = []
    role = element.get("role")
    if element.get("type") == "table":
        table = element.get("table") or {}
        if table.get("mode") == "repeat":
            return refs
        for _, _, cell in table_cells(element):
            if cell.get("bind"):
                refs.append(cell["bind"])
        return refs
    if role in ("variable", "computed"):
        if element.get("bind"):
            refs.append(element["bind"])
        for ref in (element.get("tokens") or {}).values():
            if ref:
                refs.append(ref)
    return refs


def table_cells(element):
    """(row, column index, cell) for every cell of a fixed table that takes information."""
    table = element.get("table") or {}
    if table.get("mode") == "repeat":
        return
    for row in table.get("rows", []):
        for index, cell in enumerate(row.get("cells", [])):
            if cell.get("bind") or cell.get("variable"):
                yield row, index, cell


def format_value(value, fmt="auto"):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        if fmt == "number0":
            return str(value.quantize(Decimal("1")))
        if fmt == "number2":
            return str(value.quantize(Decimal("0.01")))
        normal = value.normalize()
        text = format(normal, "f")
        return text
    if isinstance(value, float):
        return format_value(Decimal(str(value)), fmt)
    if isinstance(value, (date, datetime)):
        value = value.isoformat()[:10]
    text = str(value).strip()
    match = ISO_DATE.match(text)
    if match and fmt in ("auto", "date", "date_long"):
        y, m, d = match.groups()
        if fmt == "date_long" and 1 <= int(m) <= 12:
            return f"{int(d)} {MONTHS[int(m) - 1]} {y}"
        return f"{d}/{m}/{y}"
    if fmt in ("number0", "number2") and re.fullmatch(r"-?\d+(\.\d+)?", text):
        return format_value(Decimal(text), fmt)
    if fmt == "upper":
        return text.upper()
    if fmt == "lower":
        return text.lower()
    if fmt == "title":
        return text.title()
    return text


class Renderer:
    def __init__(self, lookup, sources, today: date, total: int):
        self.lookup = lookup  # (obj, ref) -> ResolvedValue
        self.sources = sources
        self.today = today
        self.total = total

    def value(self, obj: ResolvedObject, ref: str) -> ResolvedValue:
        parsed = parse_ref(ref)
        if parsed and parsed[0] == SYSTEM_PREFIX:
            name = parsed[1]
            if name == "serial":
                return ResolvedValue(obj.index)
            if name == "today":
                return ResolvedValue(self.today.isoformat())
            if name == "count":
                return ResolvedValue(self.total)
            return ResolvedValue(None, "invalid", note=f"Unknown system value “{name}”.")
        return self.lookup(obj, ref)

    def render(self, obj: ResolvedObject, template: dict):
        values, issues, attributes = {}, [], {}

        def problem(element, resolved, what=None):
            label = what or element_label(element)
            if resolved.status == "empty" and not is_required(element):
                return
            severity = "error" if is_required(element) else "warning"
            note = resolved.note or {
                "missing": "no value was found",
                "empty": "the value is blank",
                "ambiguous": "several records match",
                "invalid": "the value cannot be used",
                "unresolved": "it could not be computed",
            }.get(resolved.status, resolved.status)
            issues.append(Issue("value_" + resolved.status, severity, f"{label}: {note}", element=element.get("id")))

        def remember(ref, resolved):
            if ref not in attributes:
                attributes[ref] = resolved.as_dict()
                attributes[ref]["value"] = _jsonable(resolved.value)

        for element in all_elements(template):
            eid = element.get("id")
            kind = element.get("type")
            role = element.get("role", "static")
            if element.get("hidden"):
                continue

            if kind == "table":
                values[eid] = self._table(obj, element, problem, remember)
                continue

            if role not in ("variable", "computed"):
                continue  # static content is taken from the template as is

            if kind == "image":
                ref = element.get("bind")
                if not ref:
                    # An optional field left unconnected is a design choice, reported once
                    # before generation, not again on every document.
                    if is_required(element):
                        issues.append(Issue("unbound", "error",
                                            f"{element_label(element)} is not connected to any information.", element=eid))
                    values[eid] = {"status": "unbound"}
                    continue
                resolved = self.value(obj, ref)
                remember(ref, resolved)
                asset = _asset_id(resolved.value) if resolved.ok else None
                if resolved.ok and asset is None:
                    resolved = ResolvedValue(None, "invalid", resolved.provenance,
                                             note=f"“{resolved.value}” is not a photo. Bind this image to a photo source.")
                if not resolved.ok:
                    problem(element, resolved)
                    values[eid] = {"status": resolved.status, "note": resolved.note}
                else:
                    values[eid] = {"asset": asset, "status": "ok"}
                continue

            # Text: a single binding with optional prefix/suffix, or merge tokens.
            fmt = element.get("format", "auto")
            tokens = element.get("tokens") or {}
            if tokens and TOKEN.search(element.get("text") or ""):
                failed = []

                def fill(match):
                    name = match.group(1)
                    ref = tokens.get(name)
                    if not ref:
                        failed.append(ResolvedValue(None, "invalid", note=f"“{name}” is not connected to any information."))
                        return ""
                    resolved = self.value(obj, ref)
                    remember(ref, resolved)
                    if not resolved.ok:
                        failed.append(resolved)
                        return ""
                    return format_value(resolved.value, fmt)

                text = TOKEN.sub(fill, element.get("text") or "")
                for resolved in failed:
                    problem(element, resolved)
                worst = failed[0].status if failed else "ok"
                values[eid] = {"text": text, "status": worst}
                continue

            ref = element.get("bind")
            if not ref:
                if is_required(element):
                    issues.append(Issue("unbound", "error",
                                        f"{element_label(element)} is not connected to any information.", element=eid))
                values[eid] = {"text": "", "status": "unbound"}
                continue
            resolved = self.value(obj, ref)
            remember(ref, resolved)
            if resolved.note == "collection" and resolved.ok:
                resolved = ResolvedValue(None, "invalid", resolved.provenance,
                                         note="This field has several records per document; show it in a table instead.")
            if not resolved.ok:
                problem(element, resolved)
                values[eid] = {"text": "", "status": resolved.status, "note": resolved.note}
                continue
            text = format_value(resolved.value, fmt)
            values[eid] = {"text": f"{element.get('prefix', '')}{text}{element.get('suffix', '')}", "status": "ok"}

        return values, issues, attributes

    def _table(self, obj, element, problem, remember):
        table = element.get("table") or {}
        fmt = element.get("format", "auto")
        if table.get("mode") == "repeat":
            coll_conf = table.get("collection") or {}
            source = str(coll_conf.get("source") or "")
            if coll_conf.get("scope") == "all":
                src = self.sources.get(source)
                records = list(src.records) if src else []
            else:
                coll = obj.collections.get(source)
                records = coll.records if coll else []
                if coll is None:
                    problem(element, ResolvedValue(None, "missing",
                                                   note="its rows come from a source that is not linked with “many records per document”."))
            sort = coll_conf.get("sort")
            if sort:
                records = sorted(records, key=lambda r: (is_blank(r.get(sort)), str(r.get(sort) or "")))
            columns = table.get("columns", [])
            rows = [[format_value(r.get(c.get("bind") or ""), fmt) for c in columns] for r in records]
            if not rows and element.get("required", False):
                problem(element, ResolvedValue(None, "missing", note="there are no rows to show."))
            return {"rows": rows, "status": "ok", "provenance": [{"source": source, "row": r.get("_row")} for r in records]}

        cells = {}
        columns = table.get("columns", [])
        for row, col_index, cell in table_cells(element):
            ref = cell.get("bind")
            key = f"{row.get('id')}:{col_index}"
            if not ref:
                header = columns[col_index].get("header", "") if col_index < len(columns) else ""
                problem({**element, "required": cell.get("required", True), "role": "variable"},
                        ResolvedValue(None, "invalid", note="not connected to any information."),
                        what=f"{element_label(element)} › {_row_label(row)} {header}".strip())
                cells[key] = {"text": "", "status": "unbound"}
                continue
            resolved = self.value(obj, ref)
            remember(ref, resolved)
            if resolved.ok and resolved.note != "collection":
                cells[key] = {"text": format_value(resolved.value, fmt), "status": "ok"}
            else:
                if resolved.note == "collection":
                    resolved = ResolvedValue(None, "invalid", note="this field has several records per document.")
                header = _row_label(row)
                problem({**element, "required": cell.get("required", True), "role": "variable"}, resolved,
                        what=f"{element_label(element)} › {header}")
                cells[key] = {"text": "", "status": resolved.status, "note": resolved.note}
        return {"cells": cells, "status": "ok"}


def _row_label(row):
    for cell in row.get("cells", []):
        if cell.get("text") and not cell.get("bind"):
            return cell["text"]
    return "row"


def _asset_id(value):
    if isinstance(value, dict) and "asset" in value:
        value = value["asset"]
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.startswith("asset:") and value[6:].isdigit():
        return int(value[6:])
    return None


def _jsonable(value):
    if isinstance(value, Decimal):
        return format_value(value)
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value
