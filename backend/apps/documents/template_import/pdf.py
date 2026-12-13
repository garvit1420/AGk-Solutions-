"""PDF template import: the page as a faithful background, plus detected text.

Arbitrary PDF layouts cannot be reliably converted into editable structure, so
the first page is rendered as an image that becomes the template's background,
keeping its appearance exactly. The text found on the page is returned with
its position, and the builder lets the user turn any of it into a field: the
field is placed over the original text and covers it.
"""

import io

from apps.documents.sources.base import SourceError

PT_TO_MM = 25.4 / 72
RENDER_DPI = 200
MAX_DETECTED = 600
MAX_RECTS = 6000


def _merge_lines(rects):
    """Joins text pieces that sit on one line with only letter or word spacing
    between them. PDF writers often emit a word, or even a letter, per piece;
    a phrase is what the user wants to click and turn into a field."""
    lines = []  # each: [centre, height, pieces]
    for rect in sorted(rects, key=lambda r: -(r[1] + r[3]) / 2):
        left, bottom, right, top = rect
        height = top - bottom
        if height <= 0:
            continue
        centre = (top + bottom) / 2
        line = next((ln for ln in lines if abs(ln[0] - centre) <= 0.5 * max(ln[1], height)), None)
        if line is None:
            lines.append([centre, height, [rect]])
        else:
            line[2].append(rect)
            line[1] = max(line[1], height)
    merged = []
    for _, height, pieces in lines:
        run = None
        for left, bottom, right, top in sorted(pieces, key=lambda r: r[0]):
            if run and left - run[2] <= 0.7 * height:
                run = (run[0], min(run[1], bottom), max(run[2], right), max(run[3], top))
            else:
                if run:
                    merged.append(run)
                run = (left, bottom, right, top)
        if run:
            merged.append(run)
    return merged


def import_pdf(data: bytes, filename: str, save_image):
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover - dependency listed in requirements
        raise SourceError("PDF import is not available on this server.") from exc
    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as exc:  # pdfium raises its own error types
        raise SourceError("The PDF could not be opened. It may be damaged or password protected.") from exc
    try:
        if len(pdf) == 0:
            raise SourceError("The PDF has no pages.")
        page = pdf[0]
        width_pt, height_pt = page.get_size()
        scale = RENDER_DPI / 72
        bitmap = page.render(scale=scale)
        image = bitmap.to_pil().convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, "PNG", optimize=True)
        asset_id = save_image(f"{filename}-page1.png", buffer.getvalue(), raw=True)

        detected = []
        textpage = page.get_textpage()
        rects = [textpage.get_rect(i) for i in range(min(textpage.count_rects(), MAX_RECTS))]
        for i, (left, bottom, right, top) in enumerate(_merge_lines(rects)[:MAX_DETECTED]):
            content = textpage.get_text_bounded(left, bottom, right, top).strip()
            if not content:
                continue
            height = top - bottom
            detected.append({
                "id": f"t{i + 1}",
                "text": " ".join(content.split()),
                "x": round(left * PT_TO_MM, 2),
                "y": round((height_pt - top) * PT_TO_MM, 2),
                "w": round((right - left) * PT_TO_MM, 2),
                "h": round(height * PT_TO_MM, 2),
                "fontSize": round(max(height / 1.18, 4), 1),
            })
        notes = []
        if len(pdf) > 1:
            notes.append(f"The PDF has {len(pdf)} pages; the first page was imported.")
        if not detected:
            notes.append("No text was found on the page (it may be a scan). Add fields by drawing them over the page.")
        template = {
            "version": 1,
            "page": {
                "width": round(width_pt * PT_TO_MM, 2),
                "height": round(height_pt * PT_TO_MM, 2),
                "background": "#ffffff",
                "backgroundAsset": asset_id,
            },
            "elements": [],
            "import": {"kind": "pdf", "file": filename, "detected": detected},
        }
        return template, notes
    finally:
        pdf.close()
