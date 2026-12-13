"""Two semesters worked out by hand, with one backlog that is later cleared.

Components: MID is internal (30), END is external (70). Grade points here:
A 10, B 8, C 6, F 0. Data Structures carries 4 credits, Digital Logic 2.
"""

from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics.models import AssessmentComponent, GradeBand, Term
from apps.core.models import SchoolSetting
from apps.exams.models import Exam, MarkEntry
from apps.exams.tests.college import build_college, enter
from apps.reports.models import SubjectResult, TermResult
from apps.reports.services.compute import compute_results


class TabulationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        for grade, point in [("A", 10), ("B", 8), ("C", 6), ("F", 0)]:
            GradeBand.objects.filter(school=cls.school, grade=grade).update(
                grade_point=point, is_pass=grade != "F"
            )
        cls.ds.credits, cls.dl.credits = Decimal("4"), Decimal("2")
        cls.ds.save()
        cls.dl.save()
        SchoolSetting.objects.create(school=cls.school, key="result.show_unpublished_to_students", value=True)
        cls.asha, cls.bina, cls.chetan = cls.students[:3]

        # First sitting. Asha: DS 24+56=80 (A), DL 27+23=50 -> external 32.9% < 33.
        pair = [cls.asha, cls.bina]
        enter(cls.teacher, cls.ds_mid, pair, [24, 20])
        enter(cls.teacher, cls.ds_end, pair, [56, 45])
        enter(cls.teacher, cls.dl_mid, pair, [27, 15])
        enter(cls.teacher, cls.dl_end, [cls.asha], [23])
        compute_results(cls.term.id)

    def setUp(self):
        self.client = APIClient()

    def sheet(self, student, **params):
        self.client.force_authenticate(student.user)
        response = self.client.get("/api/me/tabulation/", params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def row(self, sheet, code):
        return next(r for r in sheet["subjects"] if r["code"] == code)

    def test_a_failed_component_fails_the_subject_though_the_total_passes(self):
        sheet = self.sheet(self.asha)
        dl = self.row(sheet, "CS2")
        self.assertEqual((dl["internal"], dl["external"], dl["total"], dl["max"]), (27, 23, 50, 100))
        self.assertEqual((dl["status"], dl["grade"], dl["grade_point"]), ("backlog", "F", 0))
        # SGPA = (4*10 + 2*0) / 6
        self.assertEqual((sheet["sgpa"], sheet["cgpa"]), (6.67, 6.67))
        self.assertEqual((sheet["credits_total"], sheet["credits_earned"]), (6, 4))
        self.assertEqual([b["code"] for b in sheet["backlogs"]], ["CS2"])
        self.assertEqual(sheet["status"], "backlog")

    def test_backlogs_can_be_left_out_of_the_average(self):
        SchoolSetting.objects.create(school=self.school, key="grading.backlog_counts_in_sgpa", value=False)
        self.assertEqual(self.sheet(self.asha)["sgpa"], 10)

    def test_a_missing_component_is_incomplete_and_has_no_average(self):
        sheet = self.sheet(self.bina)
        dl = self.row(sheet, "CS2")
        self.assertEqual((dl["status"], dl["external"], dl["grade"]), ("incomplete", None, ""))
        self.assertIsNone(sheet["sgpa"])
        self.assertEqual(sheet["status"], "incomplete")
        self.assertEqual(TermResult.objects.get(enrolment__student=self.bina).outcome, "incomplete")

    def test_recomputing_keeps_the_same_subject_rows(self):
        before = sorted(SubjectResult.objects.values_list("pk", flat=True))
        compute_results(self.term.id)
        self.assertEqual(sorted(SubjectResult.objects.values_list("pk", flat=True)), before)

    def second_semester(self, dl_marks):
        """A supplementary term in the same session in which only Asha sits DL."""
        supplementary = Term.objects.create(
            school=self.school, exam_scheme=self.term.exam_scheme, name="Supplementary", sequence=2,
            weight_percent=0,
        )
        for code, maximum, marks in (("SMID", 30, dl_marks[0]), ("SEND", 70, dl_marks[1])):
            part = "internal" if code == "SMID" else "external"
            component = AssessmentComponent.objects.create(
                school=self.school, term=supplementary, name=code, code=code, part=part,
                max_marks=Decimal(maximum), sequence=1 if code == "SMID" else 2,
            )
            paper = Exam.objects.create(
                school=self.school, academic_year=self.year, component=component,
                section=self.cse_a, subject=self.dl,
            )
            MarkEntry.objects.create(
                school=self.school, exam=paper, marks_obtained=marks,
                enrolment=self.asha.enrolments.get(), uploaded_by=self.teacher,
            )
        compute_results(supplementary.id)
        return supplementary

    def test_a_cleared_backlog_counts_the_second_attempt(self):
        supplementary = self.second_semester((20, 49))  # 69 -> B, 8 points
        sheet = self.sheet(self.asha)
        dl = self.row(sheet, "CS2")
        self.assertEqual((dl["attempt"], dl["status"], dl["grade_point"]), (2, "pass", 8))
        # (4*10 + 2*8) / 6
        self.assertEqual((sheet["sgpa"], sheet["cgpa"]), (9.33, 9.33))
        self.assertEqual(sheet["backlogs"], [])
        self.assertEqual(sheet["credits_earned"], 6)
        stored = TermResult.objects.get(term=supplementary)
        self.assertEqual(stored.cgpa, Decimal("9.33"))

    def test_semester_list_and_only_own_rows(self):
        self.client.force_authenticate(self.asha.user)
        self.assertEqual(
            self.client.get("/api/me/semesters/").json()["results"],
            [{"semester": 3, "status": "backlog", "sgpa": 6.67, "published": False}],
        )
        mine = {r["id"] for r in self.sheet(self.asha)["subjects"]}
        theirs = set(
            SubjectResult.objects.exclude(term_result__enrolment__student=self.asha).values_list("pk", flat=True)
        )
        self.assertFalse(mine & theirs)
        self.client.force_authenticate(self.chetan.user)
        self.assertEqual(self.client.get("/api/me/tabulation/").status_code, 404)
        self.client.force_authenticate(self.asha.user)
        self.assertEqual(self.client.get("/api/me/tabulation/", {"semester": 9}).status_code, 404)

    def test_unpublished_semesters_follow_the_setting(self):
        SchoolSetting.objects.filter(school=self.school).delete()
        self.client.force_authenticate(self.asha.user)
        self.assertEqual(self.client.get("/api/me/semesters/").json()["results"], [])
        self.assertEqual(self.client.get("/api/me/tabulation/").status_code, 404)
