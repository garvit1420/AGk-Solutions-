"""Checking and storing what a student uploads.

The type is decided by the file's first bytes, never its name. Files live under
``PRIVATE_MEDIA_ROOT``, which no URL serves.
"""

import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from django.conf import settings
from django.utils import timezone

SIGNATURES = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)
MAX_ANSWER_FILES = 5


class UploadRejected(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


@dataclass
class Checked:
    name: str
    mime: str
    extension: str
    data: bytes
    pages: int


def inspect(uploaded, field, max_mb):
    limit = max_mb * 1024 * 1024
    name = Path(uploaded.name).name[:255]
    if uploaded.size > limit:
        raise UploadRejected(field, f"{name} is larger than {max_mb} MB.")
    uploaded.seek(0)
    data = uploaded.read(limit + 1)
    if len(data) > limit:
        raise UploadRejected(field, f"{name} is larger than {max_mb} MB.")
    for signature, mime, extension in SIGNATURES:
        if data.startswith(signature):
            break
    else:
        raise UploadRejected(field, f"{name} is not a PDF, PNG or JPEG file.")

    pages = 1
    if mime == "application/pdf":
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise UploadRejected(field, f"{name} is password protected.")
                pages = document.page_count
        except UploadRejected:
            raise
        except Exception:
            raise UploadRejected(field, f"{name} could not be read as a PDF.") from None
        if pages < 1:
            raise UploadRejected(field, f"{name} has no pages.")
    return Checked(name=name, mime=mime, extension=extension, data=data, pages=pages)


def store(analysis_id, checked):
    """Writes the bytes and returns the path relative to the private root."""
    relative = Path("analyses") / str(analysis_id) / f"{uuid.uuid4().hex}.{checked.extension}"
    target = settings.PRIVATE_MEDIA_ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(checked.data)
    return relative.as_posix()


def read(upload):
    return (settings.PRIVATE_MEDIA_ROOT / upload.stored_path).read_bytes()


def delete_files(uploads):
    """Removes stored files and stamps ``deleted_at``. Safe to call twice."""
    for upload in uploads:
        if not upload.stored_path:
            continue
        path = settings.PRIVATE_MEDIA_ROOT / upload.stored_path
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()  # only succeeds once the folder is empty
        except OSError:
            pass
        upload.stored_path = ""
        upload.extracted_text = ""  # goes with the file it was read from
        upload.deleted_at = timezone.now()
        upload.save(update_fields=["stored_path", "extracted_text", "deleted_at", "updated_at"])
