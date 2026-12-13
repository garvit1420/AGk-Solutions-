"""Profile, private photo, the provisional marksheet and its verification."""

import io
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pymupdf
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.academics.models import GradeBand
from apps.exams.tests.college import build_college, enter
from apps.reports.models import MarksheetIssue, TermResult
from apps.reports.services.compute import compute_results
from apps.schools.models import Teacher

PRIVATE = Path(tempfile.mkdtemp(prefix="agk-photo-"))


def png():
    out = io.BytesIO()
    Image.new("RGB", (900, 900), "navy").save(out, "PNG")
    return out.getvalue()


@override_settings(PRIVATE_MEDIA_ROOT=PRIVATE)
class MarksheetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        for grade, point in [("A", 10), ("B", 8), ("C", 6), ("F", 0)]:
            GradeBand.objects.filter(school=cls.school, grade=grade).update(grade_point=point, is_pass=grade != "F")
        cls.asha, cls.bina = cls.students[:2]
        cls.asha.enrollment_no = "EN-2026-001"
        cls.asha.save()
        pair = [cls.asha, cls.bina]
        enter(cls.teacher, cls.ds_mid, pair, [24, 20])
        enter(cls.teacher, cls.ds_end, pair, [56, 45])
        enter(cls.teacher, cls.dl_mid, pair, [27, 15])
        enter(cls.teacher, cls.dl_end, pair, [63, 40])
        compute_results(cls.term.id)
        cls.publish()

    @classmethod
    def publish(cls):
        when = timezone.make_aware(datetime(2026, 12, 1))
        TermResult.objects.update(status=TermResult.Status.PUBLISHED, published_at=when)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PRIVATE, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.client.force_authenticate(self.asha.user)

    def download(self, semester=3):
        return self.client.get(f"/api/me/marksheet/{semester}/pdf/")

    def text(self, response):
        with pymupdf.open(stream=response.content, filetype="pdf") as document:
            return document[0].get_text()

    def verify(self, code):
        return APIClient().get(f"/verify/{code}/")

    def test_profile_is_the_students_own(self):
        body = self.client.get("/api/me/profile/").json()
        self.assertEqual(
            (body["name"], body["roll_number"], body["enrollment_no"], body["photo_url"]),
            ("Asha", 1, "EN-2026-001", None),
        )

    def test_pdf_carries_the_figures_and_reuses_one_issue(self):
        r = self.download()
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"), r.content[:200])
        text = self.text(r)
        issue = MarksheetIssue.objects.get()
        for expected in ("PROVISIONAL", "SGPA: 10", "EN-2026-001", issue.code, f"/verify/{issue.code}/"):
            self.assertIn(expected, text)
        self.assertNotIn("igitally signed", text)
        self.download()
        self.assertEqual(MarksheetIssue.objects.count(), 1)

    def test_unpublished_semesters_are_refused(self):
        TermResult.objects.update(status=TermResult.Status.DRAFT)
        self.assertEqual(self.download().status_code, 404)
        self.publish()
        self.assertEqual(self.download(5).status_code, 404)

    def test_each_student_gets_only_their_own(self):
        self.client.force_authenticate(self.bina.user)
        self.assertNotIn("EN-2026-001", self.text(self.download()))
        self.assertEqual(MarksheetIssue.objects.get().student, self.bina)

    def test_verification_shows_little_and_handles_revocation(self):
        self.download()
        issue = MarksheetIssue.objects.get()
        page = self.verify(issue.code)
        self.assertEqual(page.status_code, 200)
        html = page.content.decode()
        self.assertIn("Valid marksheet", html)
        self.assertIn("001", html)
        for private in ("Asha", "Data Structures", "EN-2026"):
            self.assertNotIn(private, html)
        self.assertEqual(self.verify("nope").status_code, 404)
        MarksheetIssue.objects.update(revoked=True)
        self.assertIn("revoked", self.verify(issue.code).content.decode())

    def test_a_changed_mark_gives_a_new_issue_and_keeps_the_old_one(self):
        self.download()
        old = MarksheetIssue.objects.get()
        from apps.exams.services.marks import upsert_marks

        upsert_marks(
            self.teacher, self.dl_end, [{"student_id": self.asha.pk, "marks": "10"}],
            reason="Recounted the sheet", correcting_published=True,
        )
        self.assertEqual(self.download().status_code, 200, "stale figures are recomputed first")
        new = MarksheetIssue.objects.exclude(pk=old.pk).get()
        self.assertNotEqual(new.payload_hash, old.payload_hash)
        self.assertEqual(self.verify(old.code).status_code, 200)

    def test_only_the_exam_cell_uploads_photos(self):
        url = f"/api/exam-cell/students/{self.asha.pk}/photo/"
        upload = lambda: self.client.post(url, {"photo": SimpleUploadedFile("p.png", png())}, format="multipart")
        self.assertEqual(upload().status_code, 403, "a student cannot")
        self.client.force_authenticate(self.teacher)
        self.assertEqual(upload().status_code, 403, "an ordinary teacher cannot")
        Teacher.objects.filter(user=self.teacher).update(is_exam_cell=True)
        self.assertEqual(upload().status_code, 200)
        bad = SimpleUploadedFile("p.png", b"not a picture")
        self.assertEqual(self.client.post(url, {"photo": bad}, format="multipart").status_code, 400)
        self.client.force_authenticate(self.asha.user)
        photo = self.client.get("/api/me/photo/")
        self.assertEqual(photo.status_code, 200)
        image = Image.open(io.BytesIO(b"".join(photo.streaming_content)))
        self.assertEqual((image.format, max(image.size)), ("JPEG", 600))
        self.assertEqual(self.download().status_code, 200, "the sheet renders with a photo")
