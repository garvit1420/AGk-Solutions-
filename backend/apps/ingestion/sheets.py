"""Reading and writing simple spreadsheets (xlsx and csv).

Uploaded sheets are untrusted. Reading is bounded (row cap, read-only mode,
formulas never evaluated), and every value written to a downloadable sheet is
neutralised so a name like "=HYPERLINK(...)" cannot become a live formula.
"""

import csv
import io
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

MAX_ROWS = 2000

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


class SheetError(Exception):
    """The file as a whole cannot be read."""


def normalise_header(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def read_rows(uploaded_file):
    """Returns (headers, rows) where rows are (row_number, {header: value}).

    Headers are normalised: lower case, letters and digits only.
    """
    suffix = Path(uploaded_file.name).suffix.lower()
    uploaded_file.seek(0)
    if suffix == ".xlsx":
        raw = _read_xlsx(uploaded_file)
    elif suffix == ".csv":
        raw = _read_csv(uploaded_file)
    else:
        raise SheetError("Only .xlsx and .csv files can be read.")

    raw = iter(raw)
    header_row = next(raw, None)
    if not header_row:
        raise SheetError("The sheet is empty.")
    headers = [normalise_header(h) for h in header_row]

    rows = []
    for offset, values in enumerate(raw, start=2):
        if all(v in (None, "") for v in values):
            continue
        if len(rows) >= MAX_ROWS:
            raise SheetError(f"The sheet has more than {MAX_ROWS} rows.")
        rows.append((offset, dict(zip(headers, values))))
    return headers, rows


def _read_xlsx(uploaded_file):
    try:
        # data_only returns cached values rather than formula text, and
        # read_only streams rows without building the whole workbook.
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many types for corrupt files
        raise SheetError("The file could not be opened as an Excel workbook.") from exc
    try:
        sheet = workbook.worksheets[0]
        for row in sheet.iter_rows(values_only=True):
            yield list(row)
    finally:
        workbook.close()


def _read_csv(uploaded_file):
    try:
        text = uploaded_file.read().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SheetError("The CSV file must be saved as UTF-8.") from exc
    yield from csv.reader(io.StringIO(text))


def find_column(headers, *prefixes):
    for header in headers:
        if any(header.startswith(p) for p in prefixes):
            return header
    return None


def safe_cell(value):
    """Stops spreadsheet apps treating text as a formula (CSV/Excel injection)."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def build_workbook(title, headers, rows, instructions=()):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title[:31]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E5E7EB")
    for row in rows:
        sheet.append([safe_cell(v) for v in row])
    for index, header in enumerate(headers, start=1):
        width = max(len(str(header)), *(len(str(r[index - 1] or "")) for r in rows)) if rows else len(str(header))
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = min(width + 3, 40)
    sheet.freeze_panes = "A2"

    if instructions:
        notes = workbook.create_sheet("Instructions")
        for line in instructions:
            notes.append([safe_cell(line)])
        notes.column_dimensions["A"].width = 100

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
