"""Information-source extraction: a registry of independent parsers.

``extractor_for(filename)`` picks the parser for an upload. Formats that are
recognised but not yet parsed (Word tables) are
registered as :class:`PendingExtractor`, so the user gets a clear "not
supported yet" status instead of a failure, and a real parser can replace the
placeholder without touching anything else.
"""

from .base import Extraction, Extractor, SourceError, UnsupportedSource  # noqa: F401
from .images import PhotoExtractor
from .pdf_tables import PdfTableExtractor
from .spreadsheet import SpreadsheetExtractor


class PendingExtractor(Extractor):
    """A format the architecture accepts but no parser handles yet."""

    def __init__(self, name, label, extensions, reason):
        self.name, self.label, self.extensions, self.reason = name, label, extensions, reason

    def extract(self, files, options, save_image):
        raise UnsupportedSource(self.reason)


EXTRACTORS: list[Extractor] = [
    SpreadsheetExtractor(),
    PhotoExtractor(),
    PdfTableExtractor(),
    PendingExtractor(
        "word_tables", "Word tables", (".docx",),
        "Reading tables out of Word files is not available yet. Copy the table into Excel and upload that. "
        "To use a Word file as the document design, use Import template instead.",
    ),
]


def extractor_for(filename: str) -> Extractor:
    for extractor in EXTRACTORS:
        if extractor.accepts(filename):
            return extractor
    raise SourceError("This file type cannot be used as a source. Upload Excel (.xlsx), CSV, images or a .zip of photos.")


def accepted_extensions():
    return sorted({ext for e in EXTRACTORS for ext in e.extensions})
