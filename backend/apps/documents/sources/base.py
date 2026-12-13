"""The contract every information-source extractor follows.

An extractor turns one uploaded document into a table: columns plus records.
Each record keeps ``_row``, its position in the original document, which is
what lets every generated value be traced back to its origin.

New formats (PDF tables, scanned images, Word tables) plug in by subclassing
:class:`Extractor` and adding an instance to ``sources.EXTRACTORS``. Nothing
else in the pipeline needs to change: relationships, bindings and generation
only ever see the extracted table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Callable

from apps.ingestion.sheets import normalise_header

MAX_RECORDS = 5000


class SourceError(Exception):
    """The document could not be read. The message is shown to the user."""


class UnsupportedSource(SourceError):
    """A recognised format that has no extractor yet."""


@dataclass
class Extraction:
    columns: list[dict]
    records: list[dict]
    extractor: str
    message: str = ""
    meta: dict = field(default_factory=dict)


# Saves an image and returns its asset id: given to extractors that produce photos.
ImageSaver = Callable[[str, bytes], int]


class Extractor:
    name = "base"
    label = "Document"
    kind = "document"
    extensions: tuple[str, ...] = ()

    def accepts(self, filename: str) -> bool:
        return Path(filename).suffix.lower() in self.extensions

    def extract(self, files, options: dict, save_image: ImageSaver) -> Extraction:  # pragma: no cover - interface
        raise NotImplementedError


def column_keys(labels):
    """Stable keys for column headings: the same heading always gets the same key,
    so re-uploading an edited file keeps every relationship and binding."""
    keys, seen = [], {}
    for index, label in enumerate(labels):
        base = normalise_header(label) or f"column{index + 1}"
        if base[0].isdigit():
            base = "c" + base
        count = seen.get(base, 0) + 1
        seen[base] = count
        keys.append(base if count == 1 else f"{base}{count}")
    return keys


def clean_value(value):
    """A JSON-safe cell value. Dates become ISO text, whole floats become ints."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0, 0) else value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat(timespec="minutes")
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        return int(value) if value.is_integer() else round(value, 6)
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, int):
        return value
    text = str(value).strip()
    return text if text else None


_DATE_TEXT = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def profile_columns(keys, labels, records):
    """Describes each column: its type, how many cells are filled, sample values."""
    columns = []
    total = len(records)
    for key, label in zip(keys, labels):
        values = [r.get(key) for r in records]
        filled = [v for v in values if v not in (None, "")]
        kinds = set()
        for v in filled[:500]:
            if isinstance(v, bool):
                kinds.add("text")
            elif isinstance(v, (int, float)):
                kinds.add("number")
            elif isinstance(v, str) and v.startswith("asset:"):
                kinds.add("image")
            elif isinstance(v, str) and _DATE_TEXT.match(v):
                kinds.add("date")
            else:
                kinds.add("text")
        kind = "empty" if not kinds else (kinds.pop() if len(kinds) == 1 else "text")
        distinct = []
        for v in filled:
            if v not in distinct:
                distinct.append(v)
            if len(distinct) == 3:
                break
        unique = len({str(v).strip().casefold() for v in filled})
        columns.append({
            "key": key,
            "label": str(label).strip() if label not in (None, "") else key,
            "kind": kind,
            "filled": len(filled),
            "unique": unique,
            "samples": distinct,
            # Every row filled and no value repeated: a good candidate to link on.
            "identifier": total > 0 and len(filled) == total and unique == total,
        })
    return columns


_SERIAL_HEADING = re.compile(r"^(s\.?\s*no\.?|sr\.?\s*no\.?|sl\.?\s*no\.?|serial(\s*(no\.?|number))?|#)$", re.I)


def _is_serial_column(label, key, records):
    if _SERIAL_HEADING.match(str(label).strip()):
        return True
    values = [r.get(key) for r in records if r.get(key) not in (None, "")]
    # Unlabelled numbering: whole numbers counting 1, 2, 3... down the sheet.
    return len(values) >= 3 and values == list(range(1, len(values) + 1))


def drop_serial_only(keys, labels, records):
    """Splits off padding rows: pre-numbered rows with nothing else in them.
    Returns (records to keep, row numbers skipped)."""
    serial = {k for k, label in zip(keys, labels) if _is_serial_column(label, k, records)}
    others = [k for k in keys if k not in serial]
    if not serial or not others:
        return records, []
    kept = [r for r in records if any(r.get(k) not in (None, "") for k in others)]
    if not kept:
        return records, []
    ids = {id(r) for r in kept}
    return kept, [r["_row"] for r in records if id(r) not in ids]
