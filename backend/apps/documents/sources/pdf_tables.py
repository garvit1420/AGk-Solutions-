"""Tables out of PDF files.

Each page is read by the most exact method that works for it:

1. ruled tables (the lines of the grid decide the cells), for text PDFs;
2. text alignment, for text PDFs without borders (flagged "check carefully");
3. OCR with Tesseract, for scanned pages (flagged, with unsure words counted).

Tesseract is a separate program; without it scanned pages are refused with a
message saying so.
"""

import csv
import io
import logging
import shutil
import subprocess

from .base import Extractor, SourceError
from .spreadsheet import table_extraction, type_numbers

# pdfminer logs every token at DEBUG, which floods the development server.
logging.getLogger("pdfminer").setLevel(logging.WARNING)

MAX_PAGES = 50
MAX_OCR_PAGES = 20
OCR_DPI = 300


def _cell(value):
    text = " ".join(str(value or "").split())
    return text or None


def ocr_available():
    return shutil.which("tesseract") is not None


def ocr_words(image):
    """Words with their positions and confidence, as Tesseract reads them."""
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    try:
        done = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6", "tsv"], input=buffer.getvalue(),
                              capture_output=True, timeout=90, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SourceError("OCR failed on this scanned page.") from exc
    words = []
    for row in csv.DictReader(io.StringIO(done.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text.strip("|[]{}_=-—"):
            continue  # not a word, or a table border read as one
        words.append({"text": text.strip("|[]"), "x": int(row["left"]), "y": int(row["top"]),
                      "w": int(row["width"]), "h": int(row["height"]), "conf": float(row["conf"])})
    return words


def words_to_rows(words):
    """Rebuilds a table from positioned words: lines by height, columns by the
    vertical strips of white space that (almost) no line writes across."""
    lines = []
    for word in sorted(words, key=lambda w: w["y"] + w["h"] / 2):
        centre = word["y"] + word["h"] / 2
        if lines and abs(centre - lines[-1][0]) <= 0.6 * word["h"]:
            lines[-1][1].append(word)
        else:
            lines.append([centre, [word]])
    phrased = []
    for _, line in lines:
        phrases = []
        for w in sorted(line, key=lambda w: w["x"]):
            if phrases and w["x"] - phrases[-1][1] <= 0.9 * w["h"]:
                phrases[-1] = [phrases[-1][0], w["x"] + w["w"], phrases[-1][2] + " " + w["text"]]
            else:
                phrases.append([w["x"], w["x"] + w["w"], w["text"]])
        phrased.append(phrases)
    table_lines = [p for p in phrased if len(p) > 1]
    if not table_lines:
        return []
    cover = {}
    for phrases in table_lines:
        for x0, x1, _ in phrases:
            for x in range(x0, x1):
                cover[x] = cover.get(x, 0) + 1
    limit = max(0, len(table_lines) // 10)
    columns, start = [], None
    for x in range(min(cover), max(cover) + 2):
        if cover.get(x, 0) > limit:
            start = x if start is None else start
        elif start is not None:
            columns.append((start, x))
            start = None
    rows = []
    for phrases in phrased:
        row = [None] * len(columns)
        for x0, x1, text in phrases:
            index = min(range(len(columns)), key=lambda i: max(columns[i][0] - (x0 + x1) / 2, (x0 + x1) / 2 - columns[i][1], 0))
            row[index] = f"{row[index]} {text}" if row[index] else text
        rows.append(row)
    return rows


class PdfTableExtractor(Extractor):
    name = "pdf_tables"
    label = "PDF tables"
    kind = "spreadsheet"
    extensions = (".pdf",)

    def extract(self, files, options, save_image):
        try:
            import pdfplumber
        except ImportError as exc:  # pragma: no cover - listed in requirements
            raise SourceError("Reading PDF tables is not available on this server.") from exc
        uploaded = files[0]
        uploaded.seek(0)
        data = uploaded.read()
        try:
            pdf = pdfplumber.open(io.BytesIO(data))
            pages = len(pdf.pages)
        except Exception as exc:  # pdfminer raises many types
            raise SourceError("The PDF could not be opened. It may be damaged or password protected.") from exc
        with pdf:
            if pages > MAX_PAGES:
                raise SourceError(f"The PDF has {pages} pages; the limit is {MAX_PAGES}. Split it into smaller files.")
            tables, methods, unsure, scanned = [], set(), 0, []
            for index, page in enumerate(pdf.pages):
                if len(page.chars) < 20 and page.images:
                    scanned.append(index)
                    continue
                found, method = [t.extract() for t in page.find_tables()], "lines"
                found = [t for t in found if len(t) > 1 and len(t[0]) > 1] or (
                    # A one-row remainder of a table carried over from the previous page.
                    [t for t in found if t and len(t[0]) > 1] if tables else [])
                if not found:
                    found, method = [t.extract() for t in page.find_tables(
                        {"vertical_strategy": "text", "horizontal_strategy": "text"})], "text"
                    found = [t for t in found if len(t) > 1 and len(t[0]) > 1]
                for table in found:
                    self._join(tables, table)
                    methods.add(method)

        if scanned and not ocr_available():
            if not tables:
                raise SourceError("This PDF is a scan (pictures of pages). Reading it needs the Tesseract OCR program, "
                                  "which is not installed on this server.")
        elif scanned:
            if len(scanned) > MAX_OCR_PAGES:
                raise SourceError(f"At most {MAX_OCR_PAGES} scanned pages can be read at once.")
            import pypdfium2 as pdfium

            document = pdfium.PdfDocument(data)
            try:
                for index in scanned:
                    words = ocr_words(document[index].render(scale=OCR_DPI / 72).to_pil().convert("L"))
                    unsure += sum(1 for w in words if w["conf"] < 70)
                    rows = words_to_rows(words)
                    if rows:
                        self._join(tables, rows)
                        methods.add("ocr")
            finally:
                document.close()
        if not tables:
            raise SourceError("No table was found in this PDF.")

        names = [f"Table {i + 1}" for i in range(len(tables))]
        chosen = options.get("sheet")
        if chosen not in names:
            chosen = names[max(range(len(tables)), key=lambda i: len(tables[i]))]
        rows = [[_cell(v) for v in row] for row in tables[names.index(chosen)]]
        type_numbers(rows)

        notes = [f"Read from {pages} page{'s' if pages != 1 else ''}."]
        if "text" in methods:
            notes.append("Some pages have no table borders, so columns were judged from text alignment: check them carefully.")
        if "ocr" in methods:
            notes.append(f"Scanned pages were read by OCR: verify the numbers against the original ({unsure} words were unclear).")
        if scanned and not ocr_available():
            notes.append(f"{len(scanned)} scanned page(s) were NOT read: OCR is not installed on this server.")
        extraction = table_extraction(rows, {**options, "sheet": chosen}, self.name,
                                      {"sheet_names": names if len(names) > 1 else [], "sheet": chosen, "pages": pages,
                                       "methods": sorted(methods)}, drop_repeated_heading=True)
        extraction.message = " ".join(notes)
        return extraction

    @staticmethod
    def _join(tables, table):
        """Appends a page's table to the one it continues (same number of columns)."""
        for existing in reversed(tables):
            if len(existing[0]) == len(table[0]):
                existing.extend(table)
                return
        tables.append(list(table))
