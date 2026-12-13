"""The document studio through its API: the acceptance scenario end to end."""

import io
import shutil
import tempfile
import zipfile

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.documents.models import DataSource, DocumentProject, GeneratedDocument
from apps.ingestion.sheets import build_workbook
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"
MEDIA = tempfile.mkdtemp(prefix="docstudio-tests-")


def xlsx(name, headers, rows, title_row=None):
    data = build_workbook("Sheet", headers, rows)
    if title_row:  # a heading line above the column names, as real school sheets have
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data))
        wb.active.insert_rows(1)
        wb.active["A1"] = title_row
        buffer = io.BytesIO()
        wb.save(buffer)
        data = buffer.getvalue()
    return SimpleUploadedFile(name, data, content_type="application/octet-stream")


def png(color="red", size=(40, 50)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return buffer.getvalue()


@override_settings(MEDIA_ROOT=MEDIA)
class StudioApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name="Alpha", code="alpha")
        cls.other_school = School.objects.create(name="Beta", code="beta")
        cls.principal = User.objects.create_staff_user(school=cls.school, role=Role.PRINCIPAL, short_username="p", password=PASSWORD)
        cls.teacher = User.objects.create_staff_user(school=cls.school, role=Role.CLASS_TEACHER, short_username="ct", password=PASSWORD)
        cls.accountant = User.objects.create_staff_user(school=cls.school, role=Role.ACCOUNTANT, short_username="a", password=PASSWORD)
        cls.outsider = User.objects.create_staff_user(school=cls.other_school, role=Role.PRINCIPAL, short_username="p", password=PASSWORD)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.principal)

    # -- helpers --------------------------------------------------------------

    def create(self, name="CSE 7th Semester ID Cards", kind="id_card", starter=None):
        body = {"name": name, "kind": kind}
        if starter:
            body["starter"] = starter
        response = self.client.post("/api/documents/projects/", body, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def upload(self, project_id, file):
        response = self.client.post(f"/api/documents/projects/{project_id}/sources/", {"files": [file]}, format="multipart")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["source"]

    def patch(self, project_id, body):
        response = self.client.patch(f"/api/documents/projects/{project_id}/", body, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def configure_id_cards(self):
        project = self.create()
        students = self.upload(project["id"], xlsx("students.xlsx", ["Roll No", "Student Name"],
                                                   [["CS-101", "Aarav Sharma"], ["CS-102", "Diya Verma"], ["CS-103", "Kabir Singh"]],
                                                   title_row="MBM University - CSE 7th semester"))
        details = self.upload(project["id"], xlsx("details.xlsx", ["Enrolment ID", "Branch", "Sem"],
                                                  [["CS-103", "Computer Science", "7th"], ["CS-101", "Computer Science", "7th"],
                                                   ["CS-102", "Computer Science", "7th"]]))
        photos = self.client.post(f"/api/documents/projects/{project['id']}/sources/",
                                  {"files": [SimpleUploadedFile("CS-101.png", png()), SimpleUploadedFile("CS-102.png", png("blue")),
                                             SimpleUploadedFile("CS-103.jpg", png("green"))]}, format="multipart")
        self.assertEqual(photos.status_code, 201, photos.content)
        photos = photos.json()["source"]
        s, d, ph = students["id"], details["id"], photos["id"]
        relationships = [
            {"id": "r1", "left": {"source": s, "column": "rollno"}, "right": {"source": d, "column": "enrolmentid"}},
            {"id": "r2", "left": {"source": s, "column": "rollno"}, "right": {"source": ph, "column": "name"}},
        ]
        template = project["template"]
        bindings = {"name": f"{s}.studentname", "course": f"{d}.branch", "roll": f"{s}.rollno", "sem": f"{d}.sem",
                    "photo": f"{ph}.photo"}
        for el in template["elements"]:
            if el["id"] in bindings:
                el["bind"] = bindings[el["id"]]
        for el in template["elements"]:
            if el["id"] == "session":
                el["text"] = "2026–27"
        self.patch(project["id"], {"relationships": relationships, "template": template})
        return project["id"], s, d, ph

    # -- acceptance scenario --------------------------------------------------

    def test_acceptance_id_cards_from_two_sources_and_photos(self):
        pid, s, d, ph = self.configure_id_cards()
        source = self.client.get(f"/api/documents/sources/{s}/").json()
        self.assertEqual(source["options"]["header_row"], 2)  # the title row was skipped
        self.assertEqual([c["label"] for c in source["columns"]], ["Roll No", "Student Name"])
        self.assertTrue(source["columns"][0]["identifier"])

        readiness = self.client.get(f"/api/documents/projects/{pid}/readiness/").json()
        self.assertTrue(readiness["can_generate"], readiness["config_issues"])
        self.assertEqual(readiness["objects"], 3)
        self.assertEqual({lnk["linked"] for lnk in readiness["links"]}, {3})
        # Only the optional fields on the back are left unconnected.
        self.assertEqual({e["id"] for e in readiness["completeness"]["elements"] if e["state"] != "bound"},
                         {"back-address", "back-dob", "back-phone", "back-email"})

        run = self.client.post(f"/api/documents/projects/{pid}/generate/").json()
        self.assertEqual(run["summary"]["total"], 3)
        self.assertEqual(run["summary"]["ready"], 3)
        self.assertEqual(run["review"]["state"], "not_connected")

        docs = self.client.get(f"/api/documents/runs/{run['id']}/documents/").json()
        kabir = next(doc for doc in docs if doc["values"]["name"]["text"] == "Kabir Singh")
        self.assertEqual(kabir["values"]["roll"]["text"], "CS-103")
        self.assertEqual(kabir["values"]["course"]["text"], "Computer Science")
        self.assertIn("asset", kabir["values"]["photo"])
        photo = self.client.get(f"/api/documents/assets/{kabir['values']['photo']['asset']}/")
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(photo["Content-Type"], "image/jpeg")

    def test_changing_a_source_regenerates_without_repeating_configuration(self):
        pid, s, d, ph = self.configure_id_cards()
        self.client.post(f"/api/documents/projects/{pid}/generate/")
        response = self.client.post(f"/api/documents/sources/{d}/replace/", {"files": [xlsx(
            "details-v2.xlsx", ["Enrolment ID", "Branch", "Sem"],
            [["CS-101", "Artificial Intelligence", "7th"], ["CS-102", "Computer Science", "7th"], ["CS-103", "Computer Science", "7th"]])]},
            format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        run = self.client.post(f"/api/documents/projects/{pid}/generate/").json()
        self.assertEqual(run["number"], 2)
        docs = self.client.get(f"/api/documents/runs/{run['id']}/documents/").json()
        self.assertEqual(docs[0]["values"]["course"]["text"], "Artificial Intelligence")

    def test_restyling_the_template_keeps_relationships_and_bindings(self):
        pid, *_ = self.configure_id_cards()
        project = self.client.get(f"/api/documents/projects/{pid}/").json()
        for el in project["template"]["elements"]:
            el["x"] += 1
            el.setdefault("style", {})["color"] = "#111111"
        self.patch(pid, {"template": project["template"]})
        self.assertTrue(self.client.get(f"/api/documents/projects/{pid}/readiness/").json()["can_generate"])

    def test_problem_records_are_flagged_never_silently_generated(self):
        project = self.create()
        s = self.upload(project["id"], xlsx("students.xlsx", ["Roll", "Name"],
                                            [[1, "Aarav"], [1, "Duplicate"], [None, "No roll"], [4, "Ishaan"], [5, "Meera"]]))
        d = self.upload(project["id"], xlsx("details.xlsx", ["Roll", "Branch", "Sem"],
                                            [[1, "CSE", 7], [4, "ECE", 7], [4, "EEE", 7]]))
        template = {"page": {"width": 54, "height": 85.6}, "elements": [
            {"id": "n", "type": "text", "role": "variable", "bind": f"{s['id']}.name", "x": 1, "y": 1, "w": 20, "h": 5},
            {"id": "b", "type": "text", "role": "variable", "bind": f"{d['id']}.branch", "x": 1, "y": 7, "w": 20, "h": 5},
        ]}
        self.patch(project["id"], {"template": template, "relationships": [
            {"left": {"source": s["id"], "column": "roll"}, "right": {"source": d["id"], "column": "roll"}}]})
        run = self.client.post(f"/api/documents/projects/{project['id']}/generate/").json()
        self.assertEqual(run["summary"], {"total": 5, "ready": 0, "needs_review": 0, "incomplete": 1, "blocked": 4})
        docs = self.client.get(f"/api/documents/runs/{run['id']}/documents/").json()
        meera = docs[4]
        self.assertEqual(meera["status"], "incomplete")  # no details record: branch left blank, not invented
        self.assertEqual(meera["values"]["b"]["text"], "")
        approve = self.client.post(f"/api/documents/runs/{run['id']}/approve/", {}, format="json")
        self.assertEqual(approve.status_code, 409)

    def test_unmapped_required_fields_prevent_generation(self):
        project = self.create()
        self.upload(project["id"], xlsx("students.xlsx", ["Roll", "Name"], [[1, "Aarav"]]))
        response = self.client.post(f"/api/documents/projects/{project['id']}/generate/")
        self.assertEqual(response.status_code, 409)
        self.assertTrue(any(i["code"] == "unbound" for i in response.json()["config_issues"]))

    def test_results_from_subject_wise_sources_with_computed_fields(self):
        project = self.create("Class 5 Annual Results", "result", starter="report-a4")
        s = self.upload(project["id"], xlsx("students.xlsx", ["Admission No", "Name", "Class"], [["A1", "Aarav", "5-A"], ["A2", "Diya", "5-A"]]))
        sources = {}
        for subject in ("English", "Hindi", "Mathematics", "Science", "Social Science", "Computer"):
            sources[subject] = self.upload(project["id"], xlsx(f"{subject}.xlsx", ["Adm", "Marks"], [["A2", 70], ["A1", 90]]))
        template = project["template"]
        rels, computed = [], [
            {"id": "total", "label": "Total", "op": "sum", "inputs": [f"{x['id']}.marks" for x in sources.values()]},
            {"id": "pct", "label": "Percentage", "op": "percent", "inputs": ["calc.total"], "params": {"max": 600}},
            {"id": "grade", "label": "Grade", "op": "grade", "inputs": ["calc.pct"], "params": {"bands": [{"min": 81, "grade": "A2"}, {"min": 0, "grade": "B"}]}},
            {"id": "result", "label": "Result", "op": "result", "inputs": [f"{x['id']}.marks" for x in sources.values()], "params": {"max": 100}},
        ]
        for i, x in enumerate(sources.values()):
            rels.append({"left": {"source": s["id"], "column": "admissionno"}, "right": {"source": x["id"], "column": "adm"}})
        for el in template["elements"]:
            if el["id"] == "marks":
                for row, src in zip(el["table"]["rows"], sources.values()):
                    row["cells"][2]["bind"] = f"{src['id']}.marks"
                    row["cells"][3]["variable"] = False
            elif el["id"] in ("total", "percent", "grade", "result"):
                el["bind"] = {"total": "calc.total", "percent": "calc.pct", "grade": "calc.grade", "result": "calc.result"}[el["id"]]
            elif el["id"] == "name":
                el["bind"] = f"{s['id']}.name"
            elif el["id"] == "class":
                el["bind"] = f"{s['id']}.class"
            elif el["id"] in ("adm", "roll"):
                el["bind"] = f"{s['id']}.admissionno"
            elif el.get("role") == "variable":
                el["required"] = False
        self.patch(project["id"], {"template": template, "relationships": rels, "computed_fields": computed})
        readiness = self.client.get(f"/api/documents/projects/{project['id']}/readiness/").json()
        self.assertTrue(readiness["can_generate"], readiness["config_issues"])
        run = self.client.post(f"/api/documents/projects/{project['id']}/generate/").json()
        docs = self.client.get(f"/api/documents/runs/{run['id']}/documents/").json()
        aarav = docs[0]
        self.assertEqual(aarav["values"]["total"]["text"], "540")
        self.assertEqual(aarav["values"]["percent"]["text"], "90")
        self.assertEqual(aarav["values"]["grade"]["text"], "A2")
        self.assertEqual(aarav["values"]["marks"]["cells"]["r3:2"]["text"], "90")

    # -- workspace management ------------------------------------------------

    def test_rename_duplicate_and_list(self):
        pid, *_ = self.configure_id_cards()
        self.patch(pid, {"name": "CSE ID Cards 2026"})
        copy = self.client.post(f"/api/documents/projects/{pid}/duplicate/").json()
        self.assertEqual(copy["name"], "CSE ID Cards 2026 (copy)")
        self.assertEqual(len(copy["sources"]), 3)
        self.assertNotEqual({x["id"] for x in copy["sources"]}, {x["id"] for x in self.client.get(f"/api/documents/projects/{pid}/").json()["sources"]})
        readiness = self.client.get(f"/api/documents/projects/{copy['id']}/readiness/").json()
        self.assertTrue(readiness["can_generate"], readiness["config_issues"])
        names = [p["name"] for p in self.client.get("/api/documents/projects/").json()]
        self.assertEqual(set(names), {"CSE ID Cards 2026", "CSE ID Cards 2026 (copy)"})

    def test_relationship_suggestions_are_offered_not_applied(self):
        project = self.create()
        s = self.upload(project["id"], xlsx("a.xlsx", ["Roll", "Name"], [[1, "A"], [2, "B"], [3, "C"]]))
        d = self.upload(project["id"], xlsx("b.xlsx", ["Reg No", "Branch"], [[3, "X"], [1, "Y"], [2, "Z"]]))
        readiness = self.client.get(f"/api/documents/projects/{project['id']}/readiness/").json()
        self.assertEqual(readiness["suggestions"][0]["left"], {"source": str(s["id"]), "column": "roll"})
        self.assertEqual(readiness["suggestions"][0]["right"], {"source": str(d["id"]), "column": "regno"})
        self.assertEqual(self.client.get(f"/api/documents/projects/{project['id']}/").json()["relationships"], [])

    def test_unsupported_formats_are_reported_not_failed_silently(self):
        project = self.create()
        for name, content, expected in (("table.docx", b"PK test", "unsupported"), ("table.pdf", b"%PDF-1.4 test", "failed")):
            source = self.upload(project["id"], SimpleUploadedFile(name, content))
            self.assertEqual(source["status"], expected, source["message"])
            self.assertTrue(source["message"])

    def test_photo_archive_source(self):
        project = self.create()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("cse/101.jpg", png())
            archive.writestr("cse/102.png", png("blue"))
            archive.writestr("__MACOSX/._101.jpg", b"junk")
            archive.writestr("notes.txt", b"not a photo")
        source = self.upload(project["id"], SimpleUploadedFile("photos.zip", buffer.getvalue()))
        self.assertEqual(source["kind"], "photos")
        self.assertEqual(source["record_count"], 2)
        self.assertEqual([c["label"] for c in source["columns"]], ["File name", "Name without extension", "Folder", "Photo"])

    # -- imports ----------------------------------------------------------------

    def test_import_pdf_template_renders_page_as_background(self):
        project = self.create()
        buffer = io.BytesIO()
        Image.new("RGB", (595, 842), "white").save(buffer, "PDF")
        response = self.client.post(f"/api/documents/projects/{project['id']}/import-template/",
                                    {"file": SimpleUploadedFile("admit.pdf", buffer.getvalue())}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        page = response.json()["template"]["page"]
        self.assertAlmostEqual(page["width"], 209.9, delta=1)
        self.assertIn("backgroundAsset", page)

    def test_import_docx_template_with_merge_fields(self):
        project = self.create()
        response = self.client.post(f"/api/documents/projects/{project['id']}/import-template/",
                                    {"file": SimpleUploadedFile("card.docx", make_docx())}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        elements = response.json()["template"]["elements"]
        texts = {e["text"]: e for e in elements if e["type"] == "text"}
        self.assertIn("Sunrise Public School", texts)
        self.assertEqual(texts["Sunrise Public School"]["style"]["fontWeight"], 700)
        name = next(e for e in elements if e.get("name") == "Student Name")
        self.assertEqual(name["role"], "variable")
        self.assertEqual(name["prefix"], "Name: ")
        cells = [e for e in elements if e["type"] == "text" and e["text"] in ("Roll", "Class")]
        self.assertEqual(len(cells), 2)
        self.assertEqual(cells[0]["y"], cells[1]["y"])
        self.assertTrue(any(e["type"] == "image" for e in elements))

    # -- permissions --------------------------------------------------------------

    def test_other_schools_and_roles_cannot_reach_projects(self):
        pid, s, *_ = self.configure_id_cards()
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.get(f"/api/documents/projects/{pid}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/documents/sources/{s}/").status_code, 404)
        self.assertEqual(self.client.get("/api/documents/projects/").json(), [])
        self.client.force_authenticate(self.accountant)
        self.assertEqual(self.client.get("/api/documents/projects/").status_code, 403)
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get(f"/api/documents/projects/{pid}/").status_code, 404)

    def test_school_records_as_a_source_respect_class_teacher_scope(self):
        year = AcademicYear.objects.create(school=self.school, name="2026-27", start_date="2026-04-01",
                                           end_date="2027-03-31", is_current=True)
        level = ClassLevel.objects.create(school=self.school, number=5)
        mine = Section.objects.create(school=self.school, class_level=level, name="A", class_teacher=self.teacher)
        other = Section.objects.create(school=self.school, class_level=level, name="B")
        for i, section in enumerate((mine, other), start=1):
            student = Student.objects.create(school=self.school, admission_number=f"S{i}", first_name=f"Kid{i}")
            Enrolment.objects.create(school=self.school, student=student, academic_year=year, section=section, roll_number=i)
        self.client.force_authenticate(self.teacher)
        project = self.create()
        response = self.client.post(f"/api/documents/projects/{project['id']}/sources/", {"dataset": "students"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["source"]["record_count"], 1)
        response = self.client.post(f"/api/documents/projects/{project['id']}/sources/",
                                    {"dataset": "students", "params": {"section": other.pk}}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(DataSource.objects.filter(project_id=project["id"]).count(), 1)
        self.assertEqual(DocumentProject.objects.get(pk=project["id"]).primary_source.kind, "school")

    def test_template_css_cannot_load_external_resources(self):
        project = self.create()
        template = project["template"]
        template["elements"][0]["style"]["background"] = "url(https://evil.example/x.png)"
        saved = self.patch(project["id"], {"template": template})
        self.assertNotIn("revision", saved.keys() - {"revision", "updated_at"})
        stored = DocumentProject.objects.get(pk=project["id"]).template
        self.assertEqual(stored["elements"][0]["style"]["background"], "")

    def test_document_approval(self):
        pid, *_ = self.configure_id_cards()
        run = self.client.post(f"/api/documents/projects/{pid}/generate/").json()
        response = self.client.post(f"/api/documents/runs/{run['id']}/approve/", {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "approved")
        self.assertEqual(GeneratedDocument.objects.filter(run_id=run["id"], approved=True).count(), 3)
        export = self.client.get(f"/api/documents/runs/{run['id']}/export/")
        self.assertEqual(export.status_code, 200)

    def test_preview_renders_one_record_with_an_unsaved_template(self):
        pid, s, d, ph = self.configure_id_cards()
        project = self.client.get(f"/api/documents/projects/{pid}/").json()
        template = project["template"]
        template["elements"].append({"id": "new", "type": "text", "role": "variable", "bind": None,
                                     "x": 1, "y": 1, "w": 10, "h": 4, "style": {}})
        response = self.client.post(f"/api/documents/projects/{pid}/preview/", {"template": template, "index": 2}, format="json")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 3)
        self.assertEqual(body["draft"]["values"]["name"]["text"], "Diya Verma")
        self.assertEqual(body["draft"]["values"]["new"]["status"], "unbound")
        self.assertEqual(body["draft"]["status"], "incomplete")


def make_docx():
    """A small Word document: a bold heading, a merge field, a table and a picture."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' \
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" ' \
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' \
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
    body = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document {w}><w:body>
<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline><wp:extent cx="720000" cy="720000"/>
<a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip r:embed="rIdImg"/></pic:blipFill></pic:pic></a:graphicData></a:graphic>
</wp:inline></w:drawing></w:r></w:p>
<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t>Sunrise Public School</w:t></w:r></w:p>
<w:p><w:r><w:t xml:space="preserve">Name: {{{{Student Name}}}}</w:t></w:r></w:p>
<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/></w:tblPr><w:tblGrid><w:gridCol w:w="3000"/><w:gridCol w:w="3000"/></w:tblGrid>
<w:tr><w:tc><w:p><w:r><w:t>Roll</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Class</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p/></w:tc><w:tc><w:p/></w:tc></w:tr></w:tbl>
<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:bottom="1440" w:left="1440" w:right="1440" w:header="720" w:footer="720"/></w:sectPr>
</w:body></w:document>"""
    rels = """<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rIdImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/logo.png"/></Relationships>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", body)
        z.writestr("word/_rels/document.xml.rels", rels)
        z.writestr("word/media/logo.png", png("navy", (60, 60)))
    return buffer.getvalue()

