"""Excel and CSV sources.

Real school sheets often start with a title row ("Sunrise School - Class 5
Marks") above the headings, so the heading row is detected, and the user can
override it. Formulas are never evaluated: Excel's cached values are read.
"""

import csv
import io
import re

from openpyxl import load_workbook

from .base import (
    MAX_RECORDS, Extraction, Extractor, SourceError, clean_value, column_keys, drop_serial_only, profile_columns,
)


_INT = re.compile(r"-?(?:[1-9]\d*|0)")
_FLOAT = re.compile(r"-?(?:[1-9]\d*|0)\.\d+")


def _detect_header(rows):
    """Index of the first row that looks like column headings."""
    sample = rows[:15]
    counts = [sum(1 for v in r if v not in (None, "")) for r in sample]
    if not counts or max(counts) == 0:
        return 0
    widest = max(counts)
    for index, (row, count) in enumerate(zip(sample, counts)):
        texts = sum(1 for v in row if isinstance(v, str) and v.strip())
        if count >= max(2, round(widest * 0.6)) and texts >= count * 0.6:
            return index
    return next(i for i, c in enumerate(counts) if c)


def type_numbers(rows):
    """Numbers read as text get their numeric type, so 101 and "101" agree.
    Values with leading zeros ("0101") stay text, as Excel keeps them."""
    for row in rows:
        for i, v in enumerate(row):
            if isinstance(v, str):
                if _INT.fullmatch(v):
                    row[i] = int(v)
                elif _FLOAT.fullmatch(v):
                    row[i] = float(v)


def table_extraction(rows, options, extractor, meta, *, drop_repeated_heading=False):
    """Turns a grid of cell values into columns and records. Shared by every
    extractor that reads a table."""
    rows = [list(r) for r in rows]
    if not any(any(v not in (None, "") for v in r) for r in rows):
        raise SourceError("The sheet is empty.")

    header_index = options.get("header_row")
    if isinstance(header_index, int) and 1 <= header_index <= len(rows):
        header_index -= 1
    else:
        header_index = _detect_header(rows)
    header = rows[header_index]
    width = max(len(r) for r in rows)
    # Drop columns that have neither a heading nor any value.
    used = [
        c for c in range(width)
        if (c < len(header) and header[c] not in (None, "")) or any(c < len(r) and r[c] not in (None, "") for r in rows[header_index + 1:])
    ]
    labels = [header[c] if c < len(header) and header[c] not in (None, "") else f"Column {c + 1}" for c in used]
    labels = [str(clean_value(lbl) if not isinstance(lbl, str) else lbl).strip() for lbl in labels]
    keys = column_keys(labels)

    records = []
    for offset, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        values = [clean_value(row[c]) if c < len(row) else None for c in used]
        if all(v in (None, "") for v in values):
            continue
        if drop_repeated_heading and [str(v or "").casefold() for v in values] == [lbl.casefold() for lbl in labels]:
            continue
        if len(records) >= MAX_RECORDS:
            raise SourceError(f"The sheet has more than {MAX_RECORDS} rows. Split it into smaller files.")
        record = {"_row": offset}
        record.update(zip(keys, values))
        records.append(record)

    keep = bool(options.get("keep_serial_rows"))
    kept, skipped = drop_serial_only(keys, labels, records)
    if not keep:
        records = kept
    if not records:
        raise SourceError("The sheet has headings but no rows of information.")
    return Extraction(
        columns=profile_columns(keys, labels, records),
        records=records,
        extractor=extractor,
        meta={**meta, "header_row": header_index + 1, "keep_serial_rows": keep,
              "skipped_rows": skipped[:500], "skipped_count": len(skipped)},
    )


class SpreadsheetExtractor(Extractor):
    name = "spreadsheet"
    label = "Spreadsheet"
    kind = "spreadsheet"
    extensions = (".xlsx", ".xlsm", ".csv")

    def extract(self, files, options, save_image):
        uploaded = files[0]
        name = uploaded.name.lower()
        sheet_names = []
        if name.endswith(".csv"):
            rows = self._csv(uploaded)
        else:
            rows, sheet_names, chosen = self._xlsx(uploaded, options.get("sheet"))
            options = {**options, "sheet": chosen}
        return table_extraction(rows, options, self.name, {"sheet_names": sheet_names, "sheet": options.get("sheet")})

    @staticmethod
    def _csv(uploaded):
        uploaded.seek(0)
        raw = uploaded.read()
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise SourceError("The CSV file's text encoding is not recognised. Save it as UTF-8.")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = []
        for row in csv.reader(io.StringIO(text), dialect):
            rows.append([v.strip() if v.strip() else None for v in row])
            if len(rows) > MAX_RECORDS + 20:
                raise SourceError(f"The file has more than {MAX_RECORDS} rows. Split it into smaller files.")
        type_numbers(rows)
        return rows

    @staticmethod
    def _xlsx(uploaded, wanted):
        uploaded.seek(0)
        try:
            workbook = load_workbook(uploaded, read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises many types for corrupt files
            raise SourceError("The file could not be opened as an Excel workbook.") from exc
        try:
            names = workbook.sheetnames
            order = ([wanted] if wanted in names else []) + [n for n in names if n != wanted]
            for name in order:
                rows = []
                for row in workbook[name].iter_rows(values_only=True):
                    rows.append(list(row))
                    if len(rows) > MAX_RECORDS + 20:
                        raise SourceError(f"The sheet has more than {MAX_RECORDS} rows. Split it into smaller files.")
                if any(any(v not in (None, "") for v in r) for r in rows):
                    return rows, names, name
            return [], names, None
        finally:
            workbook.close()
