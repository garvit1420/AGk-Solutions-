"""Plain data structures shared by every stage of the engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Attribute references are short strings so they can live in JSON templates:
#   "<source id>.<column key>"   a column of an information source
#   "calc.<computed id>"         a computed attribute
#   "sys.<name>"                 a value the system supplies (serial, today)
CALC_PREFIX = "calc"
SYSTEM_PREFIX = "sys"
SYSTEM_ATTRIBUTES = {
    "serial": "Document number",
    "today": "Date of generation",
    "count": "Documents in batch",
}


def parse_ref(ref: str) -> tuple[str, str] | None:
    """Splits "<namespace>.<key>" into its two halves, or None if malformed."""
    if not isinstance(ref, str) or "." not in ref:
        return None
    head, _, tail = ref.partition(".")
    if not head or not tail:
        return None
    return head, tail


@dataclass
class Column:
    key: str
    label: str
    kind: str = "text"  # text | number | date | image | empty


@dataclass
class SourceTable:
    """An information source as the engine sees it.

    ``records`` are dicts keyed by column key. Each carries ``_row``, its
    position in the original document (the spreadsheet row number), so every
    value can be traced back to where it came from.
    """

    id: str
    name: str
    columns: list[Column]
    records: list[dict[str, Any]]

    def column(self, key: str) -> Column | None:
        return next((c for c in self.columns if c.key == key), None)


@dataclass
class Relationship:
    """A user-declared link: ``left.column`` holds the same identity as ``right.column``.

    ``cardinality`` is read from the primary source's side: "one" means each
    object has at most one matching record on the far side, "many" means the
    far side is a collection (several records per object, e.g. one row per
    subject). ``match`` sets how strictly key values are compared.
    """

    id: str
    left_source: str
    left_column: str
    right_source: str
    right_column: str
    cardinality: str = "one"  # one | many
    match: str = "normalized"  # exact | normalized | loose


@dataclass
class ComputedField:
    id: str
    label: str
    op: str
    inputs: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Provenance:
    source: str
    row: int | None
    column: str | None = None

    def as_dict(self):
        return {"source": self.source, "row": self.row, "column": self.column}


@dataclass
class ResolvedValue:
    """An attribute's value for one object, and how it was obtained.

    ``status``:
        ok         resolved to a single, non-empty value
        empty      the record exists but the cell is blank
        missing    no linked record exists to read it from
        ambiguous  several records match where one was expected
        invalid    present, but unusable (e.g. not a number where one is needed)
        unresolved could not be computed because an input was not ok
    """

    value: Any
    status: str = "ok"
    provenance: list[Provenance] = field(default_factory=list)
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def as_dict(self):
        return {
            "value": self.value,
            "status": self.status,
            "provenance": [p.as_dict() for p in self.provenance],
            "note": self.note,
        }


@dataclass
class Link:
    """How one object connects to one related source."""

    source: str
    status: str  # linked | missing | ambiguous | collection | unreachable
    rows: list[int] = field(default_factory=list)
    key: Any = None
    via: str | None = None  # relationship id

    def as_dict(self):
        return {"source": self.source, "status": self.status, "rows": self.rows, "key": self.key, "via": self.via}


@dataclass
class Collection:
    """The records of a "many" source that belong to one object."""

    source: str
    records: list[dict[str, Any]]


@dataclass
class Issue:
    code: str
    severity: str  # error | warning | info
    message: str
    element: str | None = None
    attribute: str | None = None
    source: str | None = None
    row: int | None = None
    relationship: str | None = None

    def as_dict(self):
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class ResolvedObject:
    """One generated object: the primary record plus everything linked to it."""

    index: int
    primary_row: int
    identity: Any
    records: dict[str, dict[str, Any]] = field(default_factory=dict)  # source id -> its single record
    links: dict[str, Link] = field(default_factory=dict)
    collections: dict[str, Collection] = field(default_factory=dict)
    computed: dict[str, ResolvedValue] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    blocked: bool = False
