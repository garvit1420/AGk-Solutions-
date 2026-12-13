"""PDF tables, padding rows, the back of a card and background opacity."""

import io
import unittest
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from PIL import Image

from apps.documents.sources import pdf_tables

from . import test_api
from .test_api import xlsx

HEADERS = ["S.No.", "Roll No.", "Student Name"]


def ruled_pdf(pages):
    """A small PDF with one ruled table per page, written by hand."""
    widths = [50, 100, 200]
    streams = []
    for rows in pages:
        ops, top, height = ["0.5 w"], 750, 24
        bottom = top - height * len(rows)
        for i in range(len(rows) + 1):
            ops.append(f"50 {top - i * height} m {50 + sum(widths)} {top - i * height} l S")
        for i in range(len(widths) + 1):
            x = 50 + sum(widths[:i])
            ops.append(f"{x} {top} m {x} {bottom} l S")
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if value:
                    ops.append(f"BT /F1 12 Tf {50 + sum(widths[:c]) + 5} {top - (r + 1) * height + 8} Td ({value}) Tj ET")
        streams.append("\n".join(ops).encode())

    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(streams)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {len(streams)} >>".encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, stream in enumerate(streams):
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                       f"/Contents {5 + 2 * i} 0 R >>".encode())
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)
    return bytes(out)


# Headings on the first page only, and a last page holding nothing but serial numbers.
PAGES = [[HEADERS, ["1", "EN-101", "Asha Rao"], ["2", "EN-102", "Vikram Jain"]],
         [["3", "EN-103", "Meera Nair"], ["4", "", ""]],
         [["5", "", ""], ["6", "", ""]]]


def scanned_pdf():
    """The same first page as a picture, with no text in it."""
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(ruled_pdf(PAGES[:1]))
    image = document[0].render(scale=200 / 72).to_pil().convert("RGB")
    document.close()
    buffer = io.BytesIO()
    image.save(buffer, "PDF", resolution=200)
    return buffer.getvalue()


class TablesAndBackTests(test_api.StudioApiTests):
    def records(self, source):
        return self.client.get(f"/api/documents/sources/{source['id']}/").json()["records"]

    def test_serial_only_rows_are_skipped_reported_and_can_be_kept(self):
        project = self.create()
        source = self.upload(project["id"], xlsx("list.xlsx", ["Sr No", "Roll", "Marks"],
                                                 [[1, "A1", 50], [2, "", ""], [3, "A3", ""], [4, "", ""], [5, "", ""]]))
        self.assertEqual(source["record_count"], 2)  # blank marks do not make a row padding
        self.assertEqual(source["options"]["skipped_rows"], [3, 5, 6])
        response = self.client.patch(f"/api/documents/sources/{source['id']}/", {"keep_serial_rows": True}, format="json")
        self.assertEqual(response.json()["source"]["record_count"], 5, response.content)

    def test_unnamed_numbering_column_is_recognised(self):
        project = self.create()
        source = self.upload(project["id"], xlsx("list.xlsx", ["N", "Name"], [[1, "A"], [2, "B"], [3, "C"], [4, ""]]))
        self.assertEqual(source["record_count"], 3)

    def test_pdf_table_across_pages(self):
        project = self.create()
        source = self.upload(project["id"], SimpleUploadedFile("list.pdf", ruled_pdf(PAGES)))
        self.assertEqual(source["status"], "ready", source["message"])
        self.assertEqual([c["label"] for c in source["columns"]], HEADERS)
        self.assertEqual([r["rollno"] for r in self.records(source)], ["EN-101", "EN-102", "EN-103"])
        self.assertEqual(source["options"]["skipped_count"], 3)
        self.assertEqual(source["options"]["pages"], 3)

    def test_scan_without_ocr_says_why(self):
        project = self.create()
        with mock.patch.object(pdf_tables, "ocr_available", return_value=False):
            source = self.upload(project["id"], SimpleUploadedFile("scan.pdf", scanned_pdf()))
        self.assertEqual(source["status"], "failed")
        self.assertIn("Tesseract", source["message"])

    def test_scan_is_read_from_word_positions(self):
        def word(text, x, y, conf=95):
            return {"text": text, "x": x, "y": y, "w": 14 * len(text), "h": 28, "conf": conf}

        words = [word("Roll", 100, 100), word("Name", 500, 100), word("A1", 100, 160), word("Asha", 500, 161),
                 word("Rao", 570, 160, conf=40), word("A2", 100, 220), word("Vikram", 500, 220)]
        project = self.create()
        with mock.patch.object(pdf_tables, "ocr_available", return_value=True), \
                mock.patch.object(pdf_tables, "ocr_words", return_value=words):
            source = self.upload(project["id"], SimpleUploadedFile("scan.pdf", scanned_pdf()))
        self.assertEqual([r["name"] for r in self.records(source)], ["Asha Rao", "Vikram"], source["message"])
        self.assertIn("OCR", source["message"])
        self.assertIn("1 words were unclear", source["message"])

    @unittest.skipUnless(pdf_tables.ocr_available(), "Tesseract is not installed")
    def test_scan_with_real_ocr(self):
        project = self.create()
        source = self.upload(project["id"], SimpleUploadedFile("scan.pdf", scanned_pdf()))
        self.assertEqual(source["record_count"], 2, source["message"])

    def test_download_as_excel_is_limited_to_the_school(self):
        project = self.create()
        source = self.upload(project["id"], SimpleUploadedFile("list.pdf", ruled_pdf(PAGES)))
        response = self.client.get(f"/api/documents/sources/{source['id']}/export/")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual([c.value for c in sheet[1]], HEADERS)
        self.assertEqual(sheet.max_row, 4)
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(f"/api/documents/sources/{source['id']}/export/").status_code, 404)

    def test_back_side_is_generated_duplicated_and_opacity_clamped(self):
        project = self.create()
        source = self.upload(project["id"], xlsx("s.xlsx", ["Roll No", "Student Name", "Phone"],
                                                 [["R1", "Asha", "98290"], ["R2", "Vikram", ""]]))
        buffer = io.BytesIO()
        Image.new("RGB", (60, 40), "navy").save(buffer, "PNG")
        asset = self.client.post(f"/api/documents/projects/{project['id']}/assets/",
                                 {"file": SimpleUploadedFile("bg.png", buffer.getvalue())}, format="multipart").json()["id"]
        template = project["template"]
        template["page"]["backgroundOpacity"] = 7
        template["back"].update(backgroundAsset=asset, backgroundOpacity=0.25)
        for el in template["elements"] + template["back"]["elements"]:
            column = {"name": "studentname", "roll": "rollno", "back-phone": "phone"}.get(el["id"])
            if column:
                el["bind"] = f"{source['id']}.{column}"
            elif el.get("required"):
                el["required"] = False  # photo, programme and semester are not part of this check
        self.patch(project["id"], {"template": template})
        saved = self.client.get(f"/api/documents/projects/{project['id']}/").json()["template"]
        self.assertEqual((saved["page"]["backgroundOpacity"], saved["back"]["backgroundOpacity"]), (1.0, 0.25))

        run = self.client.post(f"/api/documents/projects/{project['id']}/generate/").json()
        docs = self.client.get(f"/api/documents/runs/{run['id']}/documents/").json()
        self.assertEqual(docs[0]["values"]["back-phone"]["text"], "98290", docs)

        copy = self.client.post(f"/api/documents/projects/{project['id']}/duplicate/").json()
        phone = next(e for e in copy["template"]["back"]["elements"] if e["id"] == "back-phone")
        self.assertNotEqual(phone["bind"], f"{source['id']}.phone")
        self.assertTrue(phone["bind"].endswith(".phone"))
        self.assertNotEqual(copy["template"]["back"]["backgroundAsset"], asset)

        clash = {**saved, "back": {"elements": [saved["elements"][0]]}}
        response = self.client.patch(f"/api/documents/projects/{project['id']}/", {"template": clash}, format="json")
        self.assertEqual(response.status_code, 400)


# Only the helpers and fixtures are inherited; the parent's tests run once, in their own module.
for _name in dir(test_api.StudioApiTests):
    if _name.startswith("test_"):
        setattr(TablesAndBackTests, _name, TablesAndBackTests.__dict__.get(_name))
