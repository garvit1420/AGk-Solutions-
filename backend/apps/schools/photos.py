"""Checking and storing a student's photo."""

import io
import uuid

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

MAX_BYTES = 2 * 1024 * 1024
MAX_SIDE = 600


class BadPhoto(ValueError):
    pass


def save_photo(student, uploaded):
    """Re-encodes the picture, which also drops location and camera data."""
    if uploaded.size > MAX_BYTES:
        raise BadPhoto("The photo must be 2 MB or smaller.")
    try:
        image = Image.open(uploaded)
        if image.format not in ("JPEG", "PNG"):
            raise BadPhoto("The photo must be a JPEG or PNG.")
        image = image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise BadPhoto("That file is not a readable picture.") from None
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    old = student.photo.name
    student.photo.save(f"{uuid.uuid4().hex}.jpg", ContentFile(out.getvalue()), save=False)
    student.save(update_fields=["photo", "updated_at"])
    if old and old != student.photo.name:
        student.photo.storage.delete(old)
