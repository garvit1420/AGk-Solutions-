"""Showing a student their own answer sheet as watermarked page images.

The watermark is the protection: anything a browser shows can be captured, so
each page says whose it is and when it was viewed. No file URL exists.
"""

import io
import uuid
from datetime import timedelta
from pathlib import Path

import pymupdf
from django.conf import settings
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from apps.analysis.models import StudyUpload
from apps.core.settings_registry import get_setting

from .models import CopyGrant, ScannedCopy

MAX_SIDE = 1600


def source_of(student_id, paper):
    """(path, mime, pages) of the student's sheet for this paper, or None."""
    candidates = [
        ScannedCopy.objects.filter(student_id=student_id, paper=paper).first(),
        StudyUpload.objects.filter(
            analysis__student_id=student_id, analysis__paper=paper,
            kind=StudyUpload.Kind.ANSWER_SHEET, deleted_at__isnull=True,
        ).exclude(stored_path="").order_by("-created_at").first(),
    ]
    for item in candidates:
        if item is not None and (settings.PRIVATE_MEDIA_ROOT / item.stored_path).is_file():
            return settings.PRIVATE_MEDIA_ROOT / item.stored_path, item.mime, item.pages
    return None


def store_copy(paper, student, checked, user):
    relative = Path("copies") / str(paper.pk) / f"{uuid.uuid4().hex}.{checked.extension}"
    target = settings.PRIVATE_MEDIA_ROOT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(checked.data)
    old = ScannedCopy.objects.filter(paper=paper, student=student).first()
    if old:
        (settings.PRIVATE_MEDIA_ROOT / old.stored_path).unlink(missing_ok=True)
        old.delete()
    return ScannedCopy.objects.create(
        school=paper.school, paper=paper, student=student, stored_path=relative.as_posix(),
        mime=checked.mime, pages=checked.pages, uploaded_by=user,
    )


def grant(query, papers):
    """Grants every paper of the query that has a sheet; returns how many."""
    days = get_setting(query.school, "copy_view.days_available")
    until = timezone.now() + timedelta(days=days)
    found = [paper for paper in papers if source_of(query.student_id, paper)]
    CopyGrant.objects.bulk_create(
        [
            CopyGrant(school=query.school, query=query, student_id=query.student_id, paper=p, expires_at=until)
            for p in found
        ]
    )
    return len(found)


def page_png(source, number, label):
    """Page ``number`` (from 1) with ``label`` across it, or None."""
    path, mime, _ = source
    if mime == "application/pdf":
        with pymupdf.open(path) as document:
            if not 1 <= number <= document.page_count:
                return None
            pixmap = document[number - 1].get_pixmap(dpi=110)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    else:
        if number != 1:
            return None
        image = Image.open(path).convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))

    size = max(16, image.width // 28)
    font = ImageFont.load_default(size=size)
    tile = Image.new("RGBA", (image.width * 2, image.height * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    step_x, step_y = int(draw.textlength(label, font=font)) + size * 3, size * 7
    for row, y in enumerate(range(0, tile.height, step_y)):
        for x in range(-(row % 2) * step_x // 2, tile.width, step_x):
            draw.text((x, y), label, font=font, fill=(200, 30, 30, 70))
    tile = tile.rotate(30, resample=Image.Resampling.BICUBIC)
    left, top = image.width // 2, image.height // 2
    overlay = tile.crop((left, top, left + image.width, top + image.height))
    image.paste(overlay, (0, 0), overlay)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
