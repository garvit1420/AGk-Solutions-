"""Viewing an answer sheet, and the optional AI hint on a query."""

import io
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.analysis.llm import provider as providers
from apps.core.models import SchoolSetting
from apps.exams.tests.college import build_college, enter
from apps.queries.models import CopyGrant, ResultQuery
from apps.queries.triage import anonymise
from apps.reports.models import SubjectResult, TermResult
from apps.reports.services.compute import compute_results
from apps.schools.models import Teacher

PRIVATE = Path(tempfile.mkdtemp(prefix="agk-copy-"))


def png():
    out = io.BytesIO()
    Image.new("RGB", (400, 500), "white").save(out, "PNG")
    return out.getvalue()


@override_settings(PRIVATE_MEDIA_ROOT=PRIVATE, ANALYSIS_MODE="sync", AI_BASE_URL="", AI_API_KEY="")
class CopyViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.asha, cls.bina = cls.students[:2]
        enter(cls.teacher, cls.ds_mid, [cls.asha], [20])
        enter(cls.teacher, cls.ds_end, [cls.asha], [50])
        compute_results(cls.term.id)
        TermResult.objects.update(status=TermResult.Status.PUBLISHED, published_at=timezone.now())
        cls.row = SubjectResult.objects.get(subject=cls.ds)
        Teacher.objects.filter(user=cls.teacher).update(is_exam_cell=True)
        SchoolSetting.objects.create(school=cls.school, key="copy_view.enabled", value=True)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PRIVATE, ignore_errors=True)

    def setUp(self):
        cache.clear()
        shutil.rmtree(PRIVATE, ignore_errors=True)
        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user)
        return self.client

    def ask(self, **extra):
        body = {"kind": "copy_view", "category": "view_answer_sheet", "subject_result_id": self.row.pk,
                "description": "I am Asha, please show my sheet.", **extra}
        r = self.as_user(self.asha.user).post("/api/me/queries/", body, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["id"]

    def approve(self, pk):
        url = f"/api/queries/{pk}/status/"
        self.as_user(self.teacher).post(url, {"to_status": "under_review"}, format="json")
        return self.client.post(url, {"to_status": "resolved", "remark": "Available."}, format="json")

    def upload_copy(self, roll="1", user=None):
        return self.as_user(user or self.teacher).post(
            f"/api/papers/{self.ds_end.pk}/scanned-copies/",
            {"roll_no": roll, "file": SimpleUploadedFile("s.png", png())}, format="multipart",
        )

    def test_approval_needs_a_sheet_then_grants_watermarked_pages(self):
        pk = self.ask()
        self.assertEqual(self.approve(pk).status_code, 400)
        self.assertEqual(self.upload_copy(user=self.ece_teacher).status_code, 403)
        self.assertEqual(self.upload_copy("99").status_code, 400)
        self.assertEqual(self.upload_copy().status_code, 201)
        r = self.client.post(f"/api/queries/{pk}/status/", {"to_status": "resolved", "remark": "Ok"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

        detail = self.as_user(self.asha.user).get(f"/api/me/queries/{pk}/").json()
        grant = detail["copies"][0]
        url = f"/api/me/copies/{grant['id']}/pages/1/"
        page = self.client.get(url)
        self.assertEqual((page.status_code, page["Content-Type"], page["Cache-Control"]), (200, "image/png", "no-store"))
        self.assertNotEqual(page.content, png())
        self.assertGreater(len(Image.open(io.BytesIO(page.content)).convert("RGB").getcolors(100000)), 1)
        self.assertEqual(self.client.get(f"/api/me/copies/{grant['id']}/pages/2/").status_code, 404)

        self.as_user(self.bina.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.as_user(self.asha.user)
        CopyGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f"/api/me/queries/{pk}/").json()["copies"], [])

    def test_triage_is_off_by_default_and_never_sees_who_asked(self):
        with mock.patch.object(providers, "get_provider") as get:
            pk = self.ask()
        get.assert_not_called()
        self.assertIsNone(ResultQuery.objects.get(pk=pk).triage)

        for key, value in (("ai.provider", "ollama"), ("ai.model", "m")):
            SchoolSetting.objects.create(school=self.school, key=key, value=value)
        ResultQuery.objects.all().delete()
        fake = mock.Mock()
        fake.generate_json.return_value = {"category": "view_answer_sheet", "summary": "Wants the sheet."}
        with mock.patch.object(providers, "get_provider", return_value=fake):
            pk = self.ask()
        prompt = " ".join(str(a) for a in fake.generate_json.call_args.args)
        self.assertNotIn("Asha", prompt)
        query = ResultQuery.objects.get(pk=pk)
        self.assertEqual((query.triage["summary"], query.status), ("Wants the sheet.", "submitted"))
        self.assertEqual(anonymise("cse-1 roll 1234567", self.asha), "[removed] roll [number]")
