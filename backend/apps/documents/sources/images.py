"""Photograph sources: single images, several at once, or a .zip archive.

Each photo becomes a record (file name, name without extension, folder, the
photo itself). Linking students to photos is then an ordinary relationship,
for example Students · Roll Number = Photos · Name without extension, so
photo mapping uses the same explicit mechanism as every other source.

Every image is decoded and re-encoded, which rejects files that are not
really images and strips embedded metadata such as camera location.
"""

import io
import zipfile
from pathlib import PurePosixPath

from PIL import Image, ImageOps, UnidentifiedImageError

from .base import Extraction, Extractor, SourceError, profile_columns

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
MAX_PHOTOS = 2000
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000


class ImageRejected(SourceError):
    pass


def normalise_image(data: bytes, max_side=1200, keep_alpha=True):
    """Re-encodes an image. Returns (bytes, content type, width, height)."""
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError) as exc:
        raise ImageRejected("This file is not a readable image.") from exc
    image = ImageOps.exif_transpose(image)
    image.thumbnail((max_side, max_side))
    out = io.BytesIO()
    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    if keep_alpha and has_alpha:
        image.convert("RGBA").save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png", image.width, image.height
    image.convert("RGB").save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue(), "image/jpeg", image.width, image.height


def _is_hidden(path: PurePosixPath):
    return any(part.startswith(".") or part == "__MACOSX" for part in path.parts)


class PhotoExtractor(Extractor):
    name = "photos"
    label = "Photographs"
    kind = "photos"
    extensions = IMAGE_EXTENSIONS + (".zip",)

    def extract(self, files, options, save_image):
        entries = []  # (path, bytes)
        for uploaded in files:
            if uploaded.name.lower().endswith(".zip"):
                entries.extend(self._archive(uploaded))
            else:
                uploaded.seek(0)
                entries.append((PurePosixPath(uploaded.name), uploaded.read()))
            if len(entries) > MAX_PHOTOS:
                raise SourceError(f"At most {MAX_PHOTOS} photographs can be added to one source.")
        if not entries:
            raise SourceError("No photographs were found. Use .jpg, .png or .webp images, or a .zip of them.")

        records, skipped = [], []
        for number, (path, data) in enumerate(sorted(entries, key=lambda e: str(e[0]).casefold()), start=1):
            try:
                asset_id = save_image(path.name, data)
            except ImageRejected:
                skipped.append(path.name)
                continue
            records.append({
                "_row": number,
                "filename": path.name,
                "name": path.stem,
                "folder": str(path.parent) if str(path.parent) != "." else "",
                "photo": f"asset:{asset_id}",
            })
        if not records:
            raise SourceError("None of the files could be read as an image.")
        keys = ["filename", "name", "folder", "photo"]
        labels = ["File name", "Name without extension", "Folder", "Photo"]
        if not any(r["folder"] for r in records):
            keys, labels = keys[:2] + keys[3:], labels[:2] + labels[3:]
            for r in records:
                r.pop("folder")
        message = f"{len(skipped)} file(s) were not images and were skipped: {', '.join(skipped[:5])}" if skipped else ""
        return Extraction(profile_columns(keys, labels, records), records, self.name, message)

    @staticmethod
    def _archive(uploaded):
        uploaded.seek(0)
        try:
            archive = zipfile.ZipFile(uploaded)
        except zipfile.BadZipFile as exc:
            raise SourceError("The .zip file could not be opened.") from exc
        with archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            if len(infos) > MAX_PHOTOS * 2:
                raise SourceError("The archive holds too many files.")
            if sum(i.file_size for i in infos) > MAX_ARCHIVE_BYTES:
                raise SourceError("The archive is too large once unpacked.")
            out = []
            for info in infos:
                path = PurePosixPath(info.filename.replace("\\", "/"))
                if _is_hidden(path) or path.suffix.lower() not in IMAGE_EXTENSIONS:
                    continue
                # Read in memory only; nothing is written to disk by path, so
                # names like "../../x" cannot escape anywhere.
                out.append((PurePosixPath(*[p for p in path.parts if p not in ("..", "/")]), archive.read(info)))
            return out
