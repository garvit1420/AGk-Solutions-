"""Teacher marks entry: single, bulk, update, history, Excel and permissions."""

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APITestCase

from apps.core.models import SchoolSetting
from apps.exams.models import MarkEntry, MarkRevision
from apps.ingestion.sheets import build_workbook
from apps.reports.models import TermResult
from apps.reports.services.compute import compute_results

from .college import build_college


class MarksEntryTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)

    def as_teacher(self):
        self.client.force_authenticate(self.teacher)

    def single(self, student, marks, paper=None, **extra):
        paper = paper or self.ds_end
        return self.client.post(
            f"/api/papers/{paper.pk}/marks/",
            {"student_id": student.pk, "marks": marks, **extra},
            format="json",
        )

    def bulk(self, rows, paper=None, **extra):
        paper = paper or self.ds_end
        body = {"rows": [{"student_id": s.pk, "marks": m} for s, m in rows], **extra}
        return self.client.post(f"/api/papers/{paper.pk}/marks/bulk/", body, format="json")

    def patch(self, mark, **body):
        return self.client.patch(f"/api/marks/{mark.pk}/", body, format="json")

    def test_papers_lists_only_the_teachers_own(self):
        self.as_teacher()
        papers = self.client.get("/api/papers/").json()["results"]
        self.assertEqual(
            {p["id"] for p in papers}, {self.ds_mid.pk, self.ds_end.pk, self.dl_mid.pk, self.dl_end.pk}
        )

    def test_roster_shows_students_without_marks(self):
        self.as_teacher()
        rows = self.client.get(f"/api/papers/{self.ds_end.pk}/roster/").json()["rows"]
        self.assertEqual([r["roll_no"] for r in rows], [1, 2, 3, 4, 5])
        self.assertEqual({r["marks"] for r in rows}, {None})

    def test_single_insert(self):
        self.as_teacher()
        response = self.single(self.students[0], 55.5)
        self.assertEqual(response.status_code, 200, response.content)
        mark = MarkEntry.objects.get()
        self.assertEqual(str(mark.marks_obtained), "55.50")
        self.assertEqual(mark.uploaded_by, self.teacher)

    def test_bulk_insert_and_students_left_out_get_no_row(self):
        self.as_teacher()
        response = self.bulk([(self.students[0], 10), (self.students[1], 20)])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(MarkEntry.objects.count(), 2)

    def test_bulk_with_bad_rows_saves_nothing_and_lists_every_one(self):
        self.as_teacher()
        response = self.bulk(
            [
                (self.students[0], 10),
                (self.students[1], 71),
                (self.students[2], -1),
                (self.students[3], 1.234),
                (self.ece_students[0], 5),
            ]
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual([e["row"] for e in response.json()["errors"]], [1, 2, 3, 4])
        self.assertEqual(MarkEntry.objects.count(), 0)

    def test_out_of_range_is_400(self):
        self.as_teacher()
        response = self.single(self.students[0], 70.01)
        self.assertEqual(response.status_code, 400)
        self.assertIn("0 to 70", response.json()["errors"][0]["message"])

    def test_duplicate_paper_student_updates_instead_of_duplicating(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        refused = self.single(self.students[0], 45)
        self.assertEqual(refused.status_code, 400, "changing a mark needs a reason")
        response = self.single(self.students[0], 45, reason="Re-totalled the script")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(MarkEntry.objects.count(), 1)
        self.assertEqual(MarkRevision.objects.count(), 1)

    def test_same_value_again_is_a_no_op(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        self.assertEqual(self.single(self.students[0], "40.00").status_code, 200)
        self.assertEqual(MarkRevision.objects.count(), 0)

    def test_update_writes_a_revision_and_history_lists_it(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        mark = MarkEntry.objects.get()
        response = self.patch(mark, marks=50, reason="Question 3 was missed")
        self.assertEqual(response.status_code, 200, response.content)
        history = self.client.get(f"/api/marks/{mark.pk}/history/").json()["results"]
        self.assertEqual(
            [(h["old_marks"], h["new_marks"], h["reason"]) for h in history],
            [("40.00", "50.00", "Question 3 was missed")],
        )

    def test_update_without_a_reason_is_400(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        mark = MarkEntry.objects.get()
        for body in ({"marks": 50}, {"marks": 50, "reason": "no"}, {"marks": 50, "reason": "x" * 201}):
            self.assertEqual(self.patch(mark, **body).status_code, 400)
        mark.refresh_from_db()
        self.assertEqual(mark.marks_obtained, 40)

    def test_teacher_without_the_assignment_is_403(self):
        self.client.force_authenticate(self.ece_teacher)
        self.assertEqual(self.single(self.students[0], 40).status_code, 403)
        self.assertEqual(self.client.get(f"/api/papers/{self.ds_end.pk}/roster/").status_code, 403)
        self.as_teacher()
        self.single(self.students[0], 40)
        mark = MarkEntry.objects.get()
        self.client.force_authenticate(self.ece_teacher)
        self.assertEqual(self.client.get(f"/api/marks/{mark.pk}/history/").status_code, 403)
        self.assertEqual(self.patch(mark, marks=1, reason="not mine").status_code, 403)

    def test_student_is_403_on_every_teacher_endpoint(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        mark = MarkEntry.objects.get()
        self.client.force_authenticate(self.students[0].user)
        self.assertEqual(self.single(self.students[0], 70).status_code, 403)
        self.assertEqual(self.bulk([(self.students[0], 70)]).status_code, 403)
        self.assertEqual(self.patch(mark, marks=70, reason="please").status_code, 403)
        self.assertEqual(self.client.get("/api/papers/").status_code, 403)
        mark.refresh_from_db()
        self.assertEqual(mark.marks_obtained, 40)

    def test_update_marks_the_result_stale_and_recompute_clears_it(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        compute_results(self.term.pk)
        mark = MarkEntry.objects.get()
        self.patch(mark, marks=50, reason="Re-evaluated")
        self.assertTrue(TermResult.objects.get().stale)
        compute_results(self.term.pk)
        result = TermResult.objects.get()
        self.assertFalse(result.stale)
        self.assertEqual(result.total_obtained, 50)

    def test_published_results_lock_the_marks_unless_allowed(self):
        self.as_teacher()
        self.single(self.students[0], 40)
        compute_results(self.term.pk)
        TermResult.objects.update(status=TermResult.Status.PUBLISHED)
        response = self.single(self.students[0], 45, reason="Late correction")
        self.assertEqual(response.status_code, 409, response.content)
        SchoolSetting.objects.create(school=self.school, key="marks.allow_edit_after_compute", value=True)
        self.assertEqual(self.single(self.students[0], 45, reason="Late correction").status_code, 200)

    def test_excel_upload_uses_the_same_rules(self):
        self.as_teacher()
        template = self.client.get(f"/api/papers/{self.ds_end.pk}/template/")
        self.assertEqual(template.status_code, 200)
        headers = ["Roll No", "Admission No", "Student Name", "Marks (max 70)"]

        def upload(rows):
            sheet = SimpleUploadedFile("m.xlsx", build_workbook("m", headers, rows))
            return self.client.post(
                f"/api/papers/{self.ds_end.pk}/upload/", {"file": sheet}, format="multipart"
            )

        bad = upload([[1, "cse-1", "", 50], [2, "cse-2", "", 99]])
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["errors"][0]["row"], 3)
        self.assertEqual(MarkEntry.objects.count(), 0)
        good = upload([[1, "cse-1", "", 50], [2, "cse-2", "", None]])
        self.assertEqual(good.status_code, 200, good.content)
        self.assertEqual(MarkEntry.objects.count(), 1)
