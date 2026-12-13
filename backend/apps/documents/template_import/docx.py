"""Word (.docx) template import: converts the document into editable elements.

Paragraphs become text elements, table cells become bordered text elements
laid out on the table's grid, pictures become image elements, and text boxes
and shapes keep their absolute positions. The header and footer are included,
since that is where institutions usually keep their logo and letterhead.

Word lays text out dynamically, so vertical positions are estimated from font
sizes and spacing. The result is close to the original rather than identical;
every element can then be moved and resized in the builder. Merge fields
written as {{Name}}, «Name» or <<Name>> become variable fields straight away.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

from apps.documents.sources.base import SourceError
from apps.documents.sources.images import ImageRejected

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
W = "{%s}" % NS["w"]
TWIP_MM = 25.4 / 1440
EMU_MM = 1 / 36000
PT_MM = 25.4 / 72
MAX_PART_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 120 * 1024 * 1024
PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}|«\s*([^«»]+?)\s*»|<<\s*([^<>]+?)\s*>>")


def _attr(el, name, ns="w"):
    if el is None:
        return None
    return el.get("{%s}%s" % (NS[ns], name))


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _family(name):
    if not name:
        return "sans"
    low = name.lower()
    if any(k in low for k in ("times", "georgia", "garamond", "cambria", "book", "serif", "palatino", "baskerville")):
        return "serif"
    if any(k in low for k in ("courier", "consolas", "mono")):
        return "mono"
    return "sans"


@dataclass
class RunStyle:
    size: float = 11.0  # points
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: str | None = None
    font: str | None = None
    caps: bool = False

    def merged(self, rpr):
        if rpr is None:
            return self
        s = RunStyle(**self.__dict__)
        sz = rpr.find("w:sz", NS)
        if sz is not None:
            s.size = _num(_attr(sz, "val"), s.size * 2) / 2
        for tag, attr in (("b", "bold"), ("i", "italic"), ("caps", "caps")):
            el = rpr.find(f"w:{tag}", NS)
            if el is not None:
                setattr(s, attr, _attr(el, "val") not in ("0", "false"))
        u = rpr.find("w:u", NS)
        if u is not None:
            s.underline = _attr(u, "val") not in ("none", "0", None)
        color = rpr.find("w:color", NS)
        if color is not None and _attr(color, "val") not in (None, "auto"):
            s.color = "#" + _attr(color, "val")
        fonts = rpr.find("w:rFonts", NS)
        if fonts is not None and (_attr(fonts, "ascii") or _attr(fonts, "hAnsi")):
            s.font = _attr(fonts, "ascii") or _attr(fonts, "hAnsi")
        return s


@dataclass
class ParaStyle:
    align: str = "left"
    before: float = 0.0  # mm
    after: float = 0.0
    line: float = 1.08  # multiple
    run: RunStyle = field(default_factory=RunStyle)

    def merged(self, ppr, rpr=None):
        s = ParaStyle(self.align, self.before, self.after, self.line, self.run.merged(rpr))
        if ppr is None:
            return s
        jc = ppr.find("w:jc", NS)
        if jc is not None:
            s.align = {"center": "center", "right": "right", "end": "right", "both": "justify",
                       "distribute": "justify"}.get(_attr(jc, "val"), "left")
        sp = ppr.find("w:spacing", NS)
        if sp is not None:
            if _attr(sp, "before") is not None:
                s.before = _num(_attr(sp, "before")) * TWIP_MM
            if _attr(sp, "after") is not None:
                s.after = _num(_attr(sp, "after")) * TWIP_MM
            if _attr(sp, "line") is not None and _attr(sp, "lineRule") in (None, "auto"):
                s.line = _num(_attr(sp, "line"), 259) / 240
        return s


class DocxImporter:
    def __init__(self, data: bytes, filename: str, save_image):
        self.filename = filename
        self.save_image = save_image
        self.notes: list[str] = []
        self.elements: list[dict] = []
        self.counter = 0
        self.skipped_images = 0
        self.dropped = 0
        self._parents, self._fallback_ids = {}, set()
        self._behind_index = 0
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise SourceError("The file is not a valid Word document.") from exc
        if sum(i.file_size for i in self.zip.infolist()) > MAX_TOTAL_BYTES:
            raise SourceError("The Word document is too large once unpacked.")
        if "word/document.xml" not in self.zip.namelist():
            raise SourceError("The file is not a Word document (.docx).")

    # -- package helpers -------------------------------------------------

    def _xml(self, name):
        info = self.zip.getinfo(name)
        if info.file_size > MAX_PART_BYTES:
            raise SourceError("The Word document is too large to import.")
        return ET.fromstring(self.zip.read(info))

    def _rels(self, part):
        path = PurePosixPath(part)
        rels_name = str(path.parent / "_rels" / (path.name + ".rels"))
        if rels_name not in self.zip.namelist():
            return {}
        root = self._xml(rels_name)
        out = {}
        for rel in root.findall("rel:Relationship", NS):
            target = rel.get("Target", "")
            if rel.get("TargetMode") == "External":
                continue
            resolved = PurePosixPath(path.parent, target)
            parts = []
            for p in resolved.parts:
                if p == "..":
                    if parts:
                        parts.pop()
                else:
                    parts.append(p)
            out[rel.get("Id")] = "/".join(parts)
        return out

    def _next_id(self, prefix):
        self.counter += 1
        return f"{prefix}{self.counter}"

    # -- styles ------------------------------------------------------------

    def _load_styles(self):
        self.default = ParaStyle(after=0.0, line=1.0)
        self.styles = {}
        if "word/styles.xml" not in self.zip.namelist():
            return
        root = self._xml("word/styles.xml")
        defaults = root.find("w:docDefaults", NS)
        if defaults is not None:
            self.default = self.default.merged(defaults.find("w:pPrDefault/w:pPr", NS),
                                               defaults.find("w:rPrDefault/w:rPr", NS))
        raw = {}
        for st in root.findall("w:style", NS):
            raw[_attr(st, "styleId")] = st

        def resolve(style_id, depth=0):
            if style_id in self.styles:
                return self.styles[style_id]
            st = raw.get(style_id)
            if st is None or depth > 10:
                return self.default
            based = st.find("w:basedOn", NS)
            base = resolve(_attr(based, "val"), depth + 1) if based is not None else self.default
            result = base.merged(st.find("w:pPr", NS), st.find("w:rPr", NS))
            self.styles[style_id] = result
            return result

        for sid in raw:
            resolve(sid)

    def _para_style(self, p):
        ppr = p.find("w:pPr", NS)
        base = self.default
        if ppr is not None:
            ps = ppr.find("w:pStyle", NS)
            if ps is not None:
                base = self.styles.get(_attr(ps, "val"), self.default)
        return base.merged(ppr)

    # -- text ----------------------------------------------------------------

    def _runs(self, p, pstyle):
        """(text, first visible run style) of a paragraph, skipping drawings."""
        parts, first = [], None
        for r in p.iter(W + "r"):
            if self._in_fallback(r):
                continue
            rstyle = pstyle.run.merged(r.find("w:rPr", NS))
            if r.find("w:rPr/w:vanish", NS) is not None:
                continue
            for child in r:
                if child.tag == W + "t":
                    if child.text:
                        parts.append(child.text.upper() if rstyle.caps else child.text)
                        if first is None and child.text.strip():
                            first = rstyle
                elif child.tag == W + "tab":
                    parts.append("    ")
                elif child.tag in (W + "br", W + "cr"):
                    if _attr(child, "type") == "page":
                        parts.append("\f")
                    else:
                        parts.append("\n")
        return "".join(parts), first or pstyle.run

    def _in_fallback(self, el):
        return id(el) in self._fallback_ids

    def _text_height(self, text, size_pt, width_mm, line):
        avg_char = size_pt * PT_MM * 0.5
        per_line = max(1, int(width_mm / avg_char)) if avg_char else 80
        lines = sum(max(1, -(-len(seg) // per_line)) for seg in (text.split("\n") or [""]))
        return lines * size_pt * PT_MM * max(line, 1.0) * 1.2

    def _text_element(self, text, rstyle, pstyle, x, y, w, h, **extra):
        style = {
            "fontSize": round(rstyle.size, 1),
            "color": rstyle.color or "#000000",
            "align": pstyle.align,
            "valign": "top",
            "lineHeight": round(max(pstyle.line, 1.0) * 1.15, 2),
            "fontFamily": _family(rstyle.font),
        }
        if rstyle.font:
            style["fontName"] = rstyle.font
        if rstyle.bold:
            style["fontWeight"] = 700
        if rstyle.italic:
            style["italic"] = True
        if rstyle.underline:
            style["underline"] = True
        style.update(extra.pop("style", {}))
        el = {"id": self._next_id("t"), "type": "text", "name": _short(text), "x": round(x, 2), "y": round(y, 2),
              "w": round(max(w, 2), 2), "h": round(max(h, 2), 2), "role": "static", "text": text, "style": style}
        el.update(extra)
        _apply_placeholders(el)
        return el

    # -- images --------------------------------------------------------------

    def _image(self, rels, rid, name_hint):
        target = rels.get(rid)
        if not target or target not in self.zip.namelist():
            return None
        suffix = PurePosixPath(target).suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"):
            self.skipped_images += 1
            return None
        try:
            return self.save_image(PurePosixPath(target).name or name_hint, self.zip.read(target))
        except ImageRejected:
            self.skipped_images += 1
            return None

    def _drawing(self, drawing, rels, para_y, ctx):
        """Element(s) for a w:drawing. Returns (elements, inline height, inline width)."""
        out = []
        holder = drawing.find("wp:inline", NS)
        anchored = holder is None
        if anchored:
            holder = drawing.find("wp:anchor", NS)
        if holder is None:
            return out, 0, 0
        ext = holder.find("wp:extent", NS)
        w = _num(ext.get("cx") if ext is not None else 0) * EMU_MM
        h = _num(ext.get("cy") if ext is not None else 0) * EMU_MM
        if anchored:
            x, y = self._anchor_position(holder, w, h, para_y, ctx)
        else:
            x, y = None, None
        blip = holder.find(".//a:blip", NS)
        if blip is not None:
            asset = self._image(rels, blip.get("{%s}embed" % NS["r"]), "image.png")
            if asset:
                out.append({"id": self._next_id("img"), "type": "image", "name": "Picture", "role": "static",
                            "x": x, "y": y, "w": round(w, 2), "h": round(h, 2), "src": {"asset": asset},
                            "fit": "contain", "style": {}, "behind": holder.get("behindDoc") == "1"})
        else:
            txbx = holder.find(".//wps:txbx/w:txbxContent", NS)
            sppr = holder.find(".//wps:spPr", NS)
            fill = sppr.find("a:solidFill/a:srgbClr", NS) if sppr is not None else None
            line = sppr.find("a:ln/a:solidFill/a:srgbClr", NS) if sppr is not None else None
            if anchored and (fill is not None or line is not None):
                style = {}
                if fill is not None:
                    style["background"] = "#" + fill.get("val")
                if line is not None:
                    style.update(borderColor="#" + line.get("val"), borderWidth=0.3)
                geom = holder.find(".//a:prstGeom", NS)
                kind = "ellipse" if geom is not None and geom.get("prst") == "ellipse" else "rect"
                out.append({"id": self._next_id("s"), "type": "shape", "name": "Shape", "role": "static", "shape": kind,
                            "x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2), "style": style,
                            "behind": True})
            if txbx is not None and anchored:
                ty = y + 1
                for p in txbx.findall("w:p", NS):
                    pstyle = self._para_style(p)
                    text, rstyle = self._runs(p, pstyle)
                    th = self._text_height(text, rstyle.size, w - 2, pstyle.line)
                    if text.strip():
                        out.append(self._text_element(text.strip(), rstyle, pstyle, x + 1, ty, w - 2, th))
                    ty += th + pstyle.after
        return out, (h if not anchored else 0), (w if not anchored else 0)

    def _anchor_position(self, holder, w, h, para_y, ctx):
        def axis(tag, size, page_size, margin_start, content_size, para_base):
            pos = holder.find(f"wp:{tag}", NS)
            rel = pos.get("relativeFrom") if pos is not None else "page"
            if rel in ("page",):
                base, span = 0, page_size
            elif rel in ("paragraph", "line", "character"):
                base, span = para_base, content_size
            else:  # margin, column, insideMargin...
                base, span = margin_start, content_size
            offset = pos.find("wp:posOffset", NS) if pos is not None else None
            align = pos.find("wp:align", NS) if pos is not None else None
            if offset is not None and offset.text:
                return base + _num(offset.text) * EMU_MM
            if align is not None and align.text:
                if align.text in ("center",):
                    return base + (span - size) / 2
                if align.text in ("right", "bottom", "outside"):
                    return base + span - size
            return base

        x = axis("positionH", w, ctx["page_w"], ctx["margin_l"], ctx["content_w"], ctx["margin_l"])
        y = axis("positionV", h, ctx["page_h"], ctx["margin_t"], ctx["page_h"] - ctx["margin_t"] - ctx["margin_b"], para_y)
        return round(x, 2), round(y, 2)

    # -- layout of a part (body, header or footer) --------------------------------

    def _layout(self, container, rels, ctx, y):
        """Lays out paragraphs and tables top to bottom from ``y``; returns the new y."""
        x0, width = ctx["margin_l"], ctx["content_w"]
        for block in container:
            if block.tag == W + "p":
                y = self._paragraph(block, rels, ctx, x0, width, y)
            elif block.tag == W + "tbl":
                y = self._table(block, rels, ctx, x0, width, y)
            elif block.tag == W + "sdt":
                content = block.find("w:sdtContent", NS)
                if content is not None:
                    y = self._layout(content, rels, ctx, y)
            if y is None:
                return None
        return y

    def _paragraph(self, p, rels, ctx, x0, width, y):
        pstyle = self._para_style(p)
        ind = p.find("w:pPr/w:ind", NS)
        left = _num(_attr(ind, "left") or _attr(ind, "start")) * TWIP_MM if ind is not None else 0
        right = _num(_attr(ind, "right") or _attr(ind, "end")) * TWIP_MM if ind is not None else 0
        y += pstyle.before
        text, rstyle = self._runs(p, pstyle)
        page_break = "\f" in text
        text = text.replace("\f", "")

        inline_h, inline_w, inline = 0.0, 0.0, []
        for drawing in p.iter(W + "drawing"):
            if self._in_fallback(drawing):
                continue
            els, ih, iw = self._drawing(drawing, rels, y, ctx)
            for el in els:
                if el["x"] is None:
                    inline.append(el)
                    inline_h = max(inline_h, ih)
                    inline_w += iw
                else:
                    self._add(el, ctx)
        for imagedata in p.iter("{%s}imagedata" % NS["v"]):
            if self._in_fallback(imagedata):
                continue
            shape = self._vml_parent(imagedata)
            sw, sh = _vml_size(shape.get("style", "") if shape is not None else "")
            asset = self._image(rels, imagedata.get("{%s}id" % NS["r"]), "image.png")
            if asset and sw and sh:
                inline.append({"id": self._next_id("img"), "type": "image", "name": "Picture", "role": "static",
                                "x": None, "y": None, "w": round(sw, 2), "h": round(sh, 2), "src": {"asset": asset},
                                "fit": "contain", "style": {}})
                inline_h = max(inline_h, sh)
                inline_w += sw

        avail = width - left - right
        if inline:
            start = x0 + left
            if pstyle.align == "center":
                start += max(0, (avail - inline_w) / 2)
            elif pstyle.align == "right":
                start += max(0, avail - inline_w)
            for el in inline:
                el["x"], el["y"] = round(start, 2), round(y, 2)
                start += el["w"]
                self._add(el, ctx)

        line_h = rstyle.size * PT_MM * max(pstyle.line, 1.0) * 1.2
        if text.strip():
            ty = y + (inline_h if inline else 0)
            th = self._text_height(text.strip("\n"), rstyle.size, avail, pstyle.line)
            self._add(self._text_element(text.strip("\n"), rstyle, pstyle, x0 + left, ty, avail, th), ctx)
            y = ty + th
        else:
            y += inline_h if inline else line_h
        y += pstyle.after
        if page_break and ctx["part"] == "body":
            return None
        return y

    def _vml_parent(self, el):
        return self._parents.get(id(el))

    def _table(self, tbl, rels, ctx, x0, width, y):
        grid = [_num(g.get(W + "w")) * TWIP_MM for g in tbl.findall("w:tblGrid/w:gridCol", NS)]
        if not grid:
            return y
        total = sum(grid)
        scale = min(1.0, width / total) if total else 1.0
        grid = [g * scale for g in grid]
        ind = tbl.find("w:tblPr/w:tblInd", NS)
        tx = x0 + (_num(_attr(ind, "w")) * TWIP_MM if ind is not None else 0)
        borders = tbl.find("w:tblPr/w:tblBorders", NS)
        style_el = tbl.find("w:tblPr/w:tblStyle", NS)
        has_borders = (borders is not None and any(_attr(b, "val") not in ("nil", "none") for b in borders)) or (
            style_el is not None and "grid" in (_attr(style_el, "val") or "").lower())
        rows = tbl.findall("w:tr", NS)
        open_merge = {}  # grid column -> element whose cell spans downward
        for r_index, tr in enumerate(rows):
            trh = tr.find("w:trPr/w:trHeight", NS)
            min_h = _num(_attr(trh, "val")) * TWIP_MM if trh is not None else 0
            col, row_cells, row_h = 0, [], max(min_h, 5.0)
            for tc in tr.findall("w:tc", NS):
                tcpr = tc.find("w:tcPr", NS)
                span = int(_num(_attr(tcpr.find("w:gridSpan", NS), "val"), 1)) if tcpr is not None and tcpr.find("w:gridSpan", NS) is not None else 1
                vmerge = tcpr.find("w:vMerge", NS) if tcpr is not None else None
                cw = sum(grid[col:col + span])
                cx = tx + sum(grid[:col])
                if vmerge is not None and _attr(vmerge, "val") in (None, "continue"):
                    row_cells.append(("continue", col, None, cw))
                    col += span
                    continue
                texts, first_r, first_p = [], None, None
                for p in tc.findall("w:p", NS):
                    pstyle = self._para_style(p)
                    t, rs = self._runs(p, pstyle)
                    texts.append(t.replace("\f", ""))
                    if first_r is None and t.strip():
                        first_r, first_p = rs, pstyle
                    for drawing in p.iter(W + "drawing"):
                        els, ih, _ = self._drawing(drawing, rels, y, ctx)
                        for el in els:
                            if el["x"] is None:
                                el["x"], el["y"] = round(cx + 1, 2), round(y + 1, 2)
                                el["w"], el["h"] = round(min(el["w"], cw - 2), 2), round(min(el["h"], 60), 2)
                                row_h = max(row_h, el["h"] + 2)
                            self._add(el, ctx)
                text = "\n".join(texts).strip("\n")
                pstyle = first_p or self.default
                rstyle = first_r or pstyle.run
                th = self._text_height(text, rstyle.size, cw - 3, pstyle.line) + 2.4 if text else 5.0
                row_h = max(row_h, th)
                style = {"padding": 1.2}
                shd = tcpr.find("w:shd", NS) if tcpr is not None else None
                if shd is not None and _attr(shd, "fill") not in (None, "auto", "FFFFFF"):
                    style["background"] = "#" + _attr(shd, "fill")
                valign = tcpr.find("w:vAlign", NS) if tcpr is not None else None
                if valign is not None:
                    style["valign"] = {"center": "middle", "bottom": "bottom"}.get(_attr(valign, "val"), "top")
                if has_borders:
                    style.update(borderWidth=0.25, borderColor="#000000")
                el = self._text_element(text, rstyle, pstyle, cx, y, cw, 5, style=style)
                el["name"] = _short(text) if text else f"Table cell {r_index + 1}.{col + 1}"
                row_cells.append(("cell", col, el, cw))
                if vmerge is not None:
                    open_merge[col] = el
                else:
                    open_merge.pop(col, None)
                col += span
            for kind, c, el, _ in row_cells:
                if kind == "cell":
                    el["h"] = round(row_h, 2)
                    if has_borders:
                        el["style"]["borderSides"] = "tl" + ("r" if c + 1 >= len(grid) or _is_last(row_cells, c) else "") + (
                            "b" if r_index == len(rows) - 1 else "")
                    self._add(el, ctx)
                elif c in open_merge:
                    open_merge[c]["h"] = round(open_merge[c]["h"] + row_h, 2)
            y += row_h
            if y > ctx["page_h"]:
                return None
        return y + 1

    def _add(self, el, ctx):
        if el.get("y") is None:
            return
        if el["y"] >= ctx["page_h"] - 0.5:
            self.dropped += 1
            return
        el["h"] = round(min(el["h"], ctx["page_h"] - el["y"]), 2)
        if el.pop("behind", False):
            self.elements.insert(self._behind_index, el)
            self._behind_index += 1
        else:
            self.elements.append(el)

    # -- entry point -------------------------------------------------------

    def run(self):
        self._load_styles()
        document = self._xml("word/document.xml")
        body = document.find("w:body", NS)
        if body is None:
            raise SourceError("The Word document has no body.")
        sect = body.find("w:sectPr", NS)
        pg = sect.find("w:pgSz", NS) if sect is not None else None
        mar = sect.find("w:pgMar", NS) if sect is not None else None
        page_w = _num(_attr(pg, "w"), 11906) * TWIP_MM
        page_h = _num(_attr(pg, "h"), 16838) * TWIP_MM
        m = {k: _num(_attr(mar, k), d) * TWIP_MM for k, d in
             (("top", 1440), ("bottom", 1440), ("left", 1440), ("right", 1440), ("header", 720), ("footer", 720))}
        ctx = {"page_w": page_w, "page_h": page_h, "margin_l": m["left"], "margin_t": m["top"], "margin_b": m["bottom"],
               "content_w": page_w - m["left"] - m["right"], "part": "body"}
        self._behind_index = 0

        doc_rels = self._rels("word/document.xml")
        # Header and footer first, so they sit behind body content.
        for ref_tag, part_kind in (("headerReference", "header"), ("footerReference", "footer")):
            refs = sect.findall(f"w:{ref_tag}", NS) if sect is not None else []
            ref = next((r for r in refs if _attr(r, "type") == "default"), refs[0] if refs else None)
            target = doc_rels.get(ref.get("{%s}id" % NS["r"])) if ref is not None else None
            if target and target in self.zip.namelist():
                root = self._xml(target)
                self._index(root)
                part_ctx = {**ctx, "part": part_kind}
                if part_kind == "header":
                    self._layout(root, self._rels(target), part_ctx, m["header"])
                else:
                    before = len(self.elements)
                    end = self._layout(root, self._rels(target), part_ctx, 0) or 0
                    shift = page_h - m["footer"] - end
                    for el in self.elements[before:]:
                        el["y"] = round(el["y"] + shift, 2)
        self._index(body)
        end = self._layout(body, doc_rels, ctx, m["top"])
        if end is None:
            self.notes.append("Only the first page of the document was imported.")
        if self.dropped:
            self.notes.append(f"{self.dropped} element(s) did not fit on the first page and were left out.")
        if self.skipped_images:
            self.notes.append(f"{self.skipped_images} picture(s) in a format the browser cannot show (such as EMF) were skipped.")
        if not self.elements:
            raise SourceError("Nothing could be imported from this document.")
        self.notes.append("Positions are estimated from the Word layout. Check the design and adjust where needed.")
        for el in self.elements:
            el.pop("behind", None)
        return {
            "version": 1,
            "page": {"width": round(page_w, 2), "height": round(page_h, 2), "background": "#ffffff"},
            "elements": self.elements,
            "import": {"kind": "docx", "file": self.filename},
        }, self.notes

    def _index(self, root):
        """Records parents (for VML) and marks mc:Fallback subtrees, which duplicate mc:Choice."""
        for parent in root.iter():
            for child in parent:
                self._parents[id(child)] = parent
        for fb in root.iter("{%s}Fallback" % NS["mc"]):
            for el in fb.iter():
                self._fallback_ids.add(id(el))


def _is_last(row_cells, col):
    return not any(c > col for _, c, _, _ in row_cells)


def _vml_size(style):
    def part(name):
        match = re.search(rf"{name}:\s*([\d.]+)(pt|in|mm|cm|px)?", style)
        if not match:
            return 0
        value, unit = float(match.group(1)), match.group(2) or "pt"
        return value * {"pt": PT_MM, "in": 25.4, "mm": 1, "cm": 10, "px": 25.4 / 96}[unit]
    return part("width"), part("height")


def _short(text, limit=36):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _apply_placeholders(el):
    """Turns merge fields into variable fields: {{Name}}, «Name» or <<Name>>."""
    text = el.get("text") or ""
    found = [m for m in PLACEHOLDER.finditer(text)]
    if not found:
        return
    names = [next(g for g in m.groups() if g) for m in found]
    if len(found) == 1:
        m = found[0]
        el.update(role="variable", bind=None, required=True, name=names[0].strip(),
                  prefix=text[: m.start()], suffix=text[m.end():], text=names[0].strip())
        return
    merged = PLACEHOLDER.sub(lambda m: "{{" + next(g for g in m.groups() if g).strip() + "}}", text)
    el.update(role="variable", required=True, text=merged, tokens={n.strip(): None for n in names},
              name=", ".join(n.strip() for n in names)[:60])


def import_docx(data: bytes, filename: str, save_image):
    return DocxImporter(data, filename, save_image).run()
