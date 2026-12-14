"""PDF pages to PNG images (and their text layer); images pass through."""

import pymupdf

MAX_SIDE = 1600


def to_images(data, mime, max_side=MAX_SIDE):
    """Returns ``([(mime, bytes), ...], text)`` for one uploaded file."""
    if mime != "application/pdf":
        return [(mime, data)], ""
    images, text = [], []
    with pymupdf.open(stream=data, filetype="pdf") as document:
        for page in document:
            longest = max(page.rect.width, page.rect.height) or max_side
            zoom = max_side / longest
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            images.append(("image/png", pixmap.tobytes("png")))
            layer = page.get_text().strip()
            if layer:
                text.append(layer)
    return images, "\n\n".join(text)
