"""Raising a query, reviewing it and correcting a mark."""

import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.academics.models import GradeBand
from apps.core.models import SchoolSetting
from apps.exams.models import MarkRevision
from apps.exams.tests.college import build_college, enter
from apps.fees.models import GatewayOrder
from apps.queries.models import QueryEvent, ResultQuery
from apps.reports.models import SubjectResult, TermResult
from apps.reports.services.compute import compute_results
from apps.schools.models import Teacher

PRIVATE = tempfile.mkdtemp()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


@override_settings(PRIVATE_MEDIA_ROOT=__import__("pathlib").Path(PRIVATE))
class QueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        for grade, point in [("A", 10), ("B", 8), ("C", 6), ("F", 0)]:
            GradeBand.objects.filter(school=cls.school, grade=grade).update(grade_point=point, is_pass=grade != "F")
        cls.asha, cls.bina = cls.students[:2]
        pair = [cls.asha, cls.bina]
        enter(cls.teacher, cls.ds_mid, pair, [24, 20])
        enter(cls.teacher, cls.ds_end, pair, [20, 45])
        enter(cls.teacher, cls.dl_mid, pair, [20, 20])
        enter(cls.teacher, cls.dl_end, pair, [40, 40])
        compute_results(cls.term.id)
        TermResult.objects.update(status=TermResult.Status.PUBLISHED, published_at=timezone.now())
        cls.row = SubjectResult.objects.get(term_result__enrolment__student=cls.asha, subject=cls.ds)
        cls.cell = cls.ece_teacher
        Teacher.objects.filter(user=cls.cell).update(is_exam_cell=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(PRIVATE, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def as_user(self, user):
        self.client.force_authenticate(user)
        return self.client

    def raise_query(self, user=None, **extra):
        body = {
            "kind": "discrepancy", "category": "totaling_error", "subject_result_id": self.row.pk,
            "description": "My end term total looks wrong.", **extra,
        }
        return self.as_user(user or self.asha.user).post("/api/me/queries/", body, format="multipart")

    def status(self, pk, to_status, user=None, remark="Checked"):
        body = {"to_status": to_status, "remark": remark}
        return self.as_user(user or self.teacher).post(f"/api/queries/{pk}/status/", body, format="json")

    def test_create_list_withdraw_and_others_cannot_see_it(self):
        r = self.raise_query(proofs=[SimpleUploadedFile("a.png", PNG)])
        self.assertEqual(r.status_code, 201, r.content)
        pk = r.json()["id"]
        self.assertEqual(len(self.client.get("/api/me/queries/").json()["results"]), 1)
        detail = self.client.get(f"/api/me/queries/{pk}/").json()
        proof = detail["proofs"][0]["id"]
        self.assertEqual(self.client.get(f"/api/me/queries/{pk}/proofs/{proof}/").status_code, 200)

        self.as_user(self.bina.user)
        for url in (f"/api/me/queries/{pk}/", f"/api/me/queries/{pk}/proofs/{proof}/"):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(f"/api/me/queries/{pk}/withdraw/").status_code, 404)

        self.as_user(self.asha.user)
        self.assertEqual(self.client.post(f"/api/me/queries/{pk}/withdraw/").json()["status"], "withdrawn")
        self.assertEqual(self.client.post(f"/api/me/queries/{pk}/withdraw/").status_code, 400)

    def test_cannot_query_a_classmates_subject_row(self):
        self.assertEqual(self.raise_query(user=self.bina.user).status_code, 404)

    def test_file_type_size_and_count(self):
        bad = SimpleUploadedFile("a.png", b"not an image")
        self.assertEqual(self.raise_query(proofs=[bad]).status_code, 400)
        big = SimpleUploadedFile("big.png", PNG + b"0" * (5 * 1024 * 1024))
        self.assertEqual(self.raise_query(proofs=[big]).status_code, 400)
        four = [SimpleUploadedFile(f"{n}.png", PNG) for n in range(4)]
        self.assertEqual(self.raise_query(proofs=four).status_code, 400)
        self.assertFalse(ResultQuery.objects.exists())

    def test_window_publication_duplicates_and_disabled_copy_view(self):
        self.assertEqual(self.raise_query(kind="copy_view", category="view_answer_sheet").status_code, 400)
        self.assertEqual(self.raise_query().status_code, 201)
        self.assertEqual(self.raise_query().status_code, 400, "one open query of a kind")
        TermResult.objects.update(published_at=timezone.now() - timedelta(days=8))
        self.assertEqual(self.raise_query(kind="reevaluation", category="scrutiny").status_code, 400)
        TermResult.objects.update(status=TermResult.Status.DRAFT)
        SchoolSetting.objects.create(school=self.school, key="result.show_unpublished_to_students", value=True)
        self.assertEqual(self.raise_query(kind="reevaluation", category="scrutiny").status_code, 400)

    def test_transitions_are_checked_and_each_writes_an_event(self):
        pk = self.raise_query().json()["id"]
        self.assertEqual(self.status(pk, "resolved").status_code, 400)
        self.assertEqual(self.status(pk, "under_review").status_code, 200)
        self.assertEqual(self.status(pk, "rejected", remark="").status_code, 400)
        self.assertEqual(self.status(pk, "rejected", remark="Total is right.").status_code, 200)
        self.assertEqual(self.status(pk, "under_review").status_code, 400)
        self.assertEqual(
            list(QueryEvent.objects.values_list("to_status", flat=True)),
            ["submitted", "under_review", "rejected"],
        )

    def test_reviewers_outside_the_assignment_get_404(self):
        pk = self.raise_query().json()["id"]
        stranger = self.ece_teacher
        Teacher.objects.filter(user=stranger).update(is_exam_cell=False)
        self.as_user(stranger)
        self.assertEqual(self.client.get("/api/queries/").json()["results"], [])
        self.assertEqual(self.client.get(f"/api/queries/{pk}/").status_code, 404)
        self.assertEqual(self.status(pk, "under_review", user=stranger).status_code, 404)

    def test_profile_corrections_are_for_the_exam_cell_only(self):
        r = self.as_user(self.asha.user).post(
            "/api/me/queries/",
            {"kind": "profile_correction", "category": "name_spelling", "description": "It is Aasha."},
            format="json",
        )
        pk = r.json()["id"]
        self.assertEqual(self.status(pk, "under_review").status_code, 404)
        self.assertEqual(self.status(pk, "under_review", user=self.cell).status_code, 200)

    def test_resolving_with_marks_revises_recomputes_and_keeps_publication(self):
        before = TermResult.objects.get(enrolment__student=self.asha).sgpa
        pk = self.raise_query().json()["id"]
        url = f"/api/queries/{pk}/resolve-with-marks/"
        body = {"paper_id": self.ds_end.pk, "new_marks": "56", "remark": "Page 4 was not added."}
        self.assertEqual(self.as_user(self.teacher).post(url, body).status_code, 400, "not under review yet")
        self.status(pk, "under_review")
        r = self.as_user(self.teacher).post(url, body)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["status"], "resolved")
        revision = MarkRevision.objects.get()
        self.assertEqual((revision.old_marks, revision.new_marks), (Decimal("20"), Decimal("56")))
        self.assertTrue(revision.reason.startswith(f"Query #{pk}:"))
        result = TermResult.objects.get(enrolment__student=self.asha)
        self.assertGreater(result.sgpa, before)
        self.assertEqual((result.status, result.stale), ("published", False))
        sheet = self.as_user(self.asha.user).get("/api/me/tabulation/").json()
        self.assertEqual(sheet["subjects"][0]["external"], 56)
        self.row.refresh_from_db()  # same row, so the query still points at it
        self.assertEqual(ResultQuery.objects.get(pk=pk).subject_result_id, self.row.pk)

    def test_the_exam_cell_can_correct_a_paper_it_does_not_teach(self):
        pk = self.raise_query().json()["id"]
        self.status(pk, "under_review", user=self.cell)
        body = {"paper_id": self.ds_end.pk, "new_marks": "30", "remark": "Recounted."}
        r = self.as_user(self.cell).post(f"/api/queries/{pk}/resolve-with-marks/", body)
        self.assertEqual(r.status_code, 200, r.content)

    def test_a_fee_hides_the_query_from_reviewers_until_paid(self):
        SchoolSetting.objects.create(school=self.school, key="queries.reevaluation_fee_paise", value=50000)
        with override_settings(
            PAYMENT_GATEWAY="razorpay", RAZORPAY_KEY_ID="rzp_test_x", RAZORPAY_KEY_SECRET="s"
        ):
            from unittest import mock

            from apps.fees.gateway import RazorpayGateway

            with mock.patch.object(RazorpayGateway, "_request", return_value={"id": "order_r", "amount": 50000}):
                r = self.raise_query(kind="reevaluation", category="scrutiny")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["awaiting_payment"])
        self.assertEqual(self.as_user(self.teacher).get("/api/queries/").json()["results"], [])
        from apps.fees import student_payments

        student_payments.record_order_payment(GatewayOrder.objects.get().pk, "pay_9", 50000)
        self.assertEqual(len(self.as_user(self.teacher).get("/api/queries/").json()["results"]), 1)

    def test_students_cannot_use_reviewer_endpoints(self):
        self.assertEqual(self.as_user(self.asha.user).get("/api/queries/").status_code, 403)
