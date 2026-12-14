"""Text from a page image, using the Tesseract program installed on the server.

With the ``ai.ocr`` setting on, the model is sent this text instead of the page
images, so a model that only reads text can be used.
"""

import shutil
import subprocess
from pathlib import Path

from django.conf import settings

WINDOWS_PATH = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
PAGE_TIMEOUT = 60


class OCRError(Exception):
    """A message that is safe to show to the user."""


def command():
    found = settings.TESSERACT_CMD or shutil.which("tesseract")
    if found:
        return found
    return str(WINDOWS_PATH) if WINDOWS_PATH.is_file() else None


def read(image):
    """The text on one PNG or JPEG page, given as bytes."""
    program = command()
    if program is None:
        raise OCRError("Tesseract OCR is not installed on the server.")
    try:
        done = subprocess.run(
            [program, "stdin", "stdout", "-l", "eng"],
            input=image,
            capture_output=True,
            timeout=PAGE_TIMEOUT,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        raise OCRError("A page could not be read by OCR. Upload a clearer PNG, JPEG or PDF.") from None
    return done.stdout.decode("utf-8", errors="replace").strip()
