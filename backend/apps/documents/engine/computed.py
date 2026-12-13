"""Computed attributes: totals, percentages, grades, results, ranks.

A computed value is only produced when every input it depends on resolved.
With a subject's marks missing there is no total, rather than a total that
silently leaves the subject out. Absent marks ("AB") count as zero, the same
rule the school's own result computation applies.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .keys import is_blank
from .model import CALC_PREFIX, ComputedField, Provenance, ResolvedObject, ResolvedValue, parse_ref

OPS = {
    "sum": "Total of the selected values",
    "average": "Average of the selected values",
    "percent": "Percentage of a maximum",
    "grade": "Grade from a grade scale",
    "result": "Pass or fail",
    "concat": "Join text together",
    "count": "Number of related records",
    "rank": "Rank among all documents",
}

ABSENT_MARKS = {"ab", "abs", "absent", "a"}
HUNDRED = Decimal("100")


class _Unresolved(Exception):
    def __init__(self, status, note):
        super().__init__(note)
        self.status = status
        self.note = note


def to_number(value):
    """A Decimal for a numeric cell, "absent" for AB, or None if not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if text.casefold() in ABSENT_MARKS:
            return "absent"
        try:
            number = Decimal(text)
        except InvalidOperation:
            return None
        return number if number.is_finite() else None
    return None


def quantize(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def dependency_order(fields: list[ComputedField]) -> tuple[list[ComputedField], set[str]]:
    """Fields ordered so inputs come first; ids in a cycle are returned separately."""
    by_id = {f.id: f for f in fields}
    order, state, cyclic = [], {}, set()

    def visit(fid, stack):
        if state.get(fid) == "done":
            return
        if state.get(fid) == "visiting":
            cyclic.update(stack[stack.index(fid):])
            return
        state[fid] = "visiting"
        for ref in by_id[fid].inputs + [by_id[fid].params.get("max_ref") or ""]:
            parsed = parse_ref(ref) if ref else None
            if parsed and parsed[0] == CALC_PREFIX and parsed[1] in by_id:
                visit(parsed[1], stack + [parsed[1]])
        state[fid] = "done"
        order.append(by_id[fid])

    for f in fields:
        visit(f.id, [f.id])
    return [f for f in order if f.id not in cyclic], cyclic


class Evaluator:
    def __init__(self, lookup, grade_bands, pass_percent):
        """``lookup(obj, ref)`` resolves an attribute; ``grade_bands`` are (min %, grade) pairs."""
        self.lookup = lookup
        self.grade_bands = sorted(grade_bands, key=lambda b: b[0], reverse=True)
        self.pass_percent = Decimal(str(pass_percent))

    # -- inputs --------------------------------------------------------------

    def _values(self, obj, field: ComputedField):
        out = []
        for ref in field.inputs:
            resolved = self.lookup(obj, ref)
            if not resolved.ok and resolved.status != "empty":
                raise _Unresolved("unresolved", resolved.note or f"An input of {field.label} is {resolved.status}.")
            if resolved.status == "empty":
                raise _Unresolved("unresolved", resolved.note or f"An input of {field.label} is blank.")
            out.append(resolved)
        return out

    def _numbers(self, obj, field: ComputedField):
        numbers, provenance = [], []
        for resolved in self._values(obj, field):
            items = resolved.value if resolved.note == "collection" else [resolved.value]
            for item in items:
                number = to_number(item)
                if number is None:
                    raise _Unresolved("invalid", f"“{item}” is not a number, so {field.label} cannot be computed.")
                numbers.append(Decimal("0") if number == "absent" else number)
            provenance.extend(resolved.provenance)
        return numbers, provenance

    def _max(self, obj, field, default=None):
        ref = field.params.get("max_ref")
        if ref:
            resolved = self.lookup(obj, ref)
            number = to_number(resolved.value) if resolved.ok else None
            if number is None or number == "absent" or number <= 0:
                raise _Unresolved("unresolved", f"The maximum for {field.label} is not available.")
            return number
        raw = field.params.get("max", default)
        number = to_number(raw) if raw not in (None, "") else None
        if number is None or number == "absent" or number <= 0:
            if default is None and raw in (None, ""):
                return None
            raise _Unresolved("invalid", f"Set a maximum above zero for {field.label}.")
        return number

    def _grade(self, percent, field):
        bands = field.params.get("bands")
        if bands:
            pairs = sorted(((Decimal(str(b["min"])), str(b["grade"])) for b in bands), key=lambda b: b[0], reverse=True)
        else:
            pairs = self.grade_bands
        if not pairs:
            raise _Unresolved("invalid", "No grade scale is set up. Add grade bands to this field or to the college.")
        for minimum, grade in pairs:
            if percent >= minimum:
                return grade
        raise _Unresolved("invalid", f"{quantize(percent, 2)}% is below every grade band.")

    # -- evaluation ----------------------------------------------------------

    def evaluate(self, obj: ResolvedObject, field: ComputedField) -> ResolvedValue:
        try:
            value, provenance = self._evaluate(obj, field)
        except _Unresolved as exc:
            return ResolvedValue(None, exc.status, note=exc.note)
        return ResolvedValue(value, "ok", provenance)

    def _evaluate(self, obj, field):
        op = field.op
        places = int(field.params.get("decimals", 2))
        if op == "sum":
            numbers, prov = self._numbers(obj, field)
            if not numbers:
                raise _Unresolved("unresolved", f"{field.label} has no values to add.")
            return sum(numbers, Decimal("0")), prov
        if op == "average":
            numbers, prov = self._numbers(obj, field)
            if not numbers:
                raise _Unresolved("unresolved", f"{field.label} has no values to average.")
            return quantize(sum(numbers, Decimal("0")) / len(numbers), places), prov
        if op == "percent":
            numbers, prov = self._numbers(obj, field)
            maximum = self._max(obj, field)
            if maximum is None:
                raise _Unresolved("invalid", f"Set the maximum marks for {field.label}.")
            return quantize(sum(numbers, Decimal("0")) / maximum * HUNDRED, places), prov
        if op == "grade":
            numbers, prov = self._numbers(obj, field)
            total = sum(numbers, Decimal("0"))
            maximum = self._max(obj, field)
            percent = total / maximum * HUNDRED if maximum else total
            return self._grade(percent, field), prov
        if op == "result":
            numbers, prov = self._numbers(obj, field)
            if not numbers:
                raise _Unresolved("unresolved", f"{field.label} has no marks to judge.")
            maximum = self._max(obj, field, default=HUNDRED)
            threshold = Decimal(str(field.params.get("pass_percent", self.pass_percent)))
            passed = all(n / maximum * HUNDRED >= threshold for n in numbers)
            return field.params.get("pass_text", "PASS") if passed else field.params.get("fail_text", "FAIL"), prov
        if op == "concat":
            parts, prov = [], []
            for ref in field.inputs:
                resolved = self.lookup(obj, ref)
                if resolved.status in ("missing", "ambiguous", "invalid", "unresolved"):
                    raise _Unresolved("unresolved", resolved.note or f"An input of {field.label} is {resolved.status}.")
                if resolved.ok and not is_blank(resolved.value):
                    parts.append(str(resolved.value).strip())
                    prov.extend(resolved.provenance)
            if not parts:
                raise _Unresolved("unresolved", f"Every part of {field.label} is blank.")
            return field.params.get("separator", " ").join(parts), prov
        if op == "count":
            source = field.params.get("source")
            coll = obj.collections.get(source)
            if coll is None:
                raise _Unresolved("unresolved", f"{field.label} needs a source linked with “many records per document”.")
            return Decimal(len(coll.records)), [Provenance(source, r["_row"]) for r in coll.records]
        if op == "rank":
            raise _Unresolved("unresolved", "Ranks are assigned once every document is computed.")
        raise _Unresolved("invalid", f"Unknown computation “{op}”.")


def assign_ranks(objects, field: ComputedField, lookup):
    """Competition ranking (1, 2, 2, 4) on the first input, highest first."""
    scored = []
    for obj in objects:
        resolved = lookup(obj, field.inputs[0]) if field.inputs else ResolvedValue(None, "invalid")
        number = to_number(resolved.value) if resolved.ok else None
        if obj.blocked or number is None or number == "absent":
            obj.computed[field.id] = ResolvedValue(None, "unresolved", note=f"{field.label}: the value to rank by is not available.")
        else:
            scored.append((number, obj, resolved.provenance))
    scored.sort(key=lambda s: s[0], reverse=True)
    rank, previous = 0, None
    for position, (number, obj, prov) in enumerate(scored, start=1):
        if number != previous:
            rank, previous = position, number
        obj.computed[field.id] = ResolvedValue(Decimal(rank), "ok", prov)
