"""Importing an institution's existing document as a template.

Two routes, chosen by the user:

editable    Word only. The document is converted into elements (text,
            table cells, pictures) that can each be selected and turned into
            a static or variable field.
appearance  The page is rendered as a background image that keeps its exact
            look, and fields are placed over it. PDFs always use this route;
            Word documents can when LibreOffice is installed on the server to
            convert them to PDF first.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from apps.documents.sources.base import SourceError

from .docx import import_docx
from .pdf import import_pdf

MAX_TEMPLATE_BYTES = 15 * 1024 * 1024


def office_converter():
    return shutil.which("soffice") or shutil.which("libreoffice")


def capabilities():
    return {"docx_editable": True, "docx_appearance": bool(office_converter()), "pdf": True}


def _docx_to_pdf(data: bytes) -> bytes:
    binary = office_converter()
    if not binary:
        raise SourceError("Exact-appearance import of Word files needs LibreOffice on the server. Use the editable import instead.")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "template.docx"
        src.write_bytes(data)
        try:
            subprocess.run(
                [binary, f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--convert-to", "pdf",
                 "--outdir", tmp, str(src)],
                check=True, timeout=90, capture_output=True,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise SourceError("The Word document could not be converted. Try the editable import instead.") from exc
        out = Path(tmp) / "template.pdf"
        if not out.exists():
            raise SourceError("The Word document could not be converted. Try the editable import instead.")
        return out.read_bytes()


def import_template(data: bytes, filename: str, mode: str, save_image):
    """Returns (template, notes). ``save_image(name, bytes, raw=False)`` stores an image."""
    if len(data) > MAX_TEMPLATE_BYTES:
        raise SourceError("The file is too large. The maximum is 15 MB.")
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        if not data.startswith(b"%PDF"):
            raise SourceError("The file does not look like a PDF.")
        return import_pdf(data, filename, save_image)
    if suffix == ".docx":
        if not data.startswith(b"PK\x03\x04"):
            raise SourceError("The file does not look like a Word document.")
        if mode == "appearance":
            template, notes = import_pdf(_docx_to_pdf(data), filename, save_image)
            template["import"]["kind"] = "docx"
            return template, notes
        return import_docx(data, filename, save_image)
    if suffix == ".doc":
        raise SourceError("Old .doc files cannot be imported. Open it in Word and save it as .docx.")
    raise SourceError("Import a Word document (.docx) or a PDF.")
