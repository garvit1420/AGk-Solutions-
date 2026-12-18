"""Checking sheets against the teacher's brief, and approving the marks."""

from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.analysis import ocr
from apps.analysis.tests import test_analysis
from apps.audit.models import AuditLog
from apps.exams.models import MarkEntry, MarkRevision


class MarksCheckingTests(test_analysis.AnalysisTests):
    def submit(self, *args, **extra):
        extra.setdefault("kind", "marking")
        return super().submit(*args, **extra)

    def test_the_two_are_kept_apart(self):
        checked = self.done()
        self.assertEqual([s["name"] for s in checked["steps"]][-1], "evaluate")  # no advice call
        self.assertEqual(self.release(checked["id"]).status_code, 409)
        self.assertEqual(self.feedback(), [])
        url = f"/api/papers/{self.ds_mid.pk}/analysis-batches/"
        self.assertEqual(self.client.get(url).json()["results"], [])
        self.assertEqual(len(self.client.get(url + "?kind=marking").json()["results"]), 1)
        summary = self.client.get(f"/api/papers/{self.ds_mid.pk}/analysis-summary/").json()
        self.assertEqual(summary["analysed"], 0)

        advice = self.submit(kind="feedback", instructions="Ignored for advice").json()["items"][0]["id"]
        self.assertEqual(self.approve(advice, ["1", "1"]).status_code, 409)
        self.assertNotIn("Ignored for advice", self.fake.calls[-2]["user"])

    def approve(self, pk, marks, **extra):
        return self.client.post(f"/api/analyses/{pk}/marks/", {"marks": marks, **extra}, format="json")

    def mark(self):
        return MarkEntry.objects.filter(exam=self.ds_mid, enrolment__student=self.me).first()

    def test_the_brief_reaches_the_checking_step_and_is_offered_again(self):
        response = self.submit(syllabus="Stacks and trees", instructions="Half marks for correct steps")
        self.assertEqual(response.status_code, 202, response.content)
        evaluate = next(c for c in self.fake.calls if c["stage"] == "EvaluationOut")
        self.assertIn("Stacks and trees", evaluate["user"])
        self.assertIn("Half marks for correct steps", evaluate["user"])
        last = self.client.get(f"/api/papers/{self.ds_mid.pk}/analysis-batches/?kind=marking").json()["last"]
        self.assertEqual(last, {"syllabus": "Stacks and trees", "instructions": "Half marks for correct steps"})

    def test_a_brief_that_is_too_long_is_refused(self):
        response = self.submit(instructions="x" * 2001)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fake.calls, [])

    def test_reading_a_sheet_writes_no_marks(self):
        MarkEntry.objects.filter(exam=self.ds_mid).delete()
        body = self.done()
        self.assertIsNone(self.mark())
        self.assertIsNone(body["marks_approved"])
        self.assertEqual(body["result_json"]["questions"][0]["answer"], "A LIFO structure.")

    def test_approving_saves_the_total_of_the_teachers_marks(self):
        MarkEntry.objects.filter(exam=self.ds_mid).delete()
        pk = self.done()["id"]
        response = self.approve(pk, ["4.5", "1"])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.mark().marks_obtained, Decimal("5.5"))
        self.assertEqual([q["awarded"] for q in response.json()["result_json"]["questions"]], [4.5, 1.0])
        entry = AuditLog.objects.get(action=AuditLog.Action.MARKS_APPROVED)
        self.assertIn("AI suggested 3.5, teacher approved 5.5", entry.summary)

    def test_changing_a_mark_already_entered_needs_a_reason(self):
        MarkEntry.objects.filter(exam=self.ds_mid).delete()
        pk = self.done()["id"]
        self.approve(pk, ["4", "1"])
        refused = self.approve(pk, ["5", "1"])
        self.assertEqual(refused.status_code, 400)
        self.assertIn("reason", refused.json()["detail"])
        self.assertEqual(self.mark().marks_obtained, Decimal("5"))
        self.assertEqual(self.approve(pk, ["5", "1"], reason="Re-read question one").status_code, 200)
        self.assertEqual(self.mark().marks_obtained, Decimal("6"))
        self.assertEqual(MarkRevision.objects.filter(mark=self.mark()).count(), 1)

    def test_a_mark_above_the_question_maximum_saves_nothing(self):
        MarkEntry.objects.filter(exam=self.ds_mid).delete()
        pk = self.done()["id"]
        for marks in (["6", "1"], ["-1", "1"], ["abc", "1"], ["1"]):
            self.assertEqual(self.approve(pk, marks).status_code, 400, marks)
        self.assertIsNone(self.mark())

    def test_the_teacher_sees_what_was_uploaded_and_read(self):
        self.configure(**{"analysis.keep_files": True})
        body = self.submit(syllabus="Stacks").json()
        detail = self.detail(body["items"][0]["id"])
        uploads = {u["kind"]: u for u in detail["uploads"]}
        self.assertEqual(set(uploads), {"question_paper", "answer_sheet"})
        self.assertIn("Define a stack", uploads["question_paper"]["text"])
        self.assertEqual(uploads["answer_sheet"]["name"], "1.pdf")
        self.assertEqual(detail["syllabus"], "Stacks")
        paper = self.client.get(f"/api/analyses/{detail['id']}/sheet/?kind=question_paper")
        self.assertEqual(paper.status_code, 200)

    def test_the_text_goes_when_the_files_go(self):
        self.configure(**{"analysis.keep_files": False, "copy_view.enabled": False})
        uploads = self.done()["uploads"]
        self.assertEqual([(u["mime"], u["text"]) for u in uploads], [(None, ""), (None, "")])

    def test_text_can_be_read_first_without_storing_or_asking_the_model(self):
        url = f"/api/papers/{self.ds_mid.pk}/extract-text/"
        sheet = SimpleUploadedFile("q.pdf", (test_analysis.SAMPLES / "question_paper.pdf").read_bytes())
        response = self.client.post(url, {"files": [sheet]}, format="multipart")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("Define a stack", response.json()["results"][0]["text"])
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.stored_files(), [])
        self.client.force_authenticate(self.me.user)
        self.assertEqual(self.client.post(url, {}, format="multipart").status_code, 403)

    def test_the_corrected_text_is_what_gets_checked(self):
        self.configure(**{"ai.ocr": True})
        with mock.patch.object(ocr, "read", return_value="garbled") as read:
            response = self.submit(question_text="Q1 Define a stack (5)", sheet_texts=["A stack is LIFO, fixed"])
        self.assertEqual(response.status_code, 202, response.content)
        read.assert_not_called()
        self.assertIn("Q1 Define a stack (5)", self.fake.calls[0]["user"])
        self.assertIn("A stack is LIFO, fixed", self.fake.calls[1]["user"])
        uploads = self.detail(response.json()["items"][0]["id"])["uploads"]
        self.assertEqual([u["reviewed"] for u in uploads], [True, True])

    def test_only_the_papers_teacher_sees_the_sheet_and_approves(self):
        self.configure(**{"analysis.keep_files": True})
        pk = self.done()["id"]
        sheet = self.client.get(f"/api/analyses/{pk}/sheet/")
        self.assertEqual(sheet.status_code, 200)
        self.assertEqual(sheet["Content-Type"], "application/pdf")
        self.assertEqual(sheet["X-Frame-Options"], "SAMEORIGIN")
        self.client.force_authenticate(self.me.user)
        self.assertEqual(self.client.get(f"/api/analyses/{pk}/sheet/").status_code, 403)
        self.assertEqual(self.approve(pk, ["1", "1"]).status_code, 403)


# Imported only as a base class; its own tests run from their module.
for name in [n for n in vars(test_analysis.AnalysisTests) if n.startswith("test_")]:
    setattr(MarksCheckingTests, name, None)
