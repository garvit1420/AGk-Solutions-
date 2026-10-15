"""Marks sheet template, upload and permission tests."""

import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeScale,
    Subject,
    TeacherAssignment,
    Term,
)
from apps.accounts.constants import Role
from apps.exams.models import Exam, ExamAttendance, MarkEntry
from apps.ingestion.sheets import build_workbook, safe_cell
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"


class UploadTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        year = AcademicYear.objects.create(school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True)
        level = ClassLevel.objects.create(school=s, number=7)
        cls.section = Section.objects.create(school=s, class_level=level, name="A")
        scale = GradeScale.objects.create(school=s, name="G")
        scheme = ExamScheme.objects.create(school=s, name="S", academic_year=year, grade_scale=scale)
        scheme.class_levels.add(level)
        term = Term.objects.create(school=s, exam_scheme=scheme, name="Term 1", weight_percent=100)
        component = AssessmentComponent.objects.create(school=s, term=term, name="HY", code="HY", max_marks=80)
        subject = Subject.objects.create(school=s, class_level=level, name="Maths", code="MATH")
        cls.exam = Exam.objects.create(school=s, academic_year=year, component=component, section=cls.section, subject=subject)
        cls.enrolments = []
        for roll in (1, 2, 3):
            st = Student.objects.create(school=s, admission_number=f"A-{roll}", first_name=f"Kid{roll}")
            cls.enrolments.append(Enrolment.objects.create(school=s, student=st, academic_year=year, section=cls.section, roll_number=roll))
        cls.teacher = User.objects.create_staff_user(school=s, role=Role.SUBJECT_TEACHER, short_username="math", password=PASSWORD)
        cls.other_teacher = User.objects.create_staff_user(school=s, role=Role.SUBJECT_TEACHER, short_username="eng", password=PASSWORD)
        TeacherAssignment.objects.create(school=s, academic_year=year, teacher=cls.teacher, section=cls.section, subject=subject)

    def sheet(self, rows, name="marks.xlsx"):
        data = build_workbook("s", ["Roll No", "Admission No", "Student Name", "Attendance (P/A/E)", "Marks (max 80)"], rows)
        return SimpleUploadedFile(name, data, content_type="application/octet-stream")

    def upload(self, file, user=None):
        self.client.force_authenticate(user or self.teacher)
        return self.client.post(f"/api/exams/{self.exam.pk}/upload/", {"file": file}, format="multipart")

    def test_template_lists_every_student(self):
        self.client.force_authenticate(self.teacher)
        response = self.client.get(f"/api/exams/{self.exam.pk}/template/")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
        self.assertEqual([row[0] for row in sheet.iter_rows(min_row=2, values_only=True)], [1, 2, 3])

    def test_valid_sheet_is_imported(self):
        response = self.upload(self.sheet([[1, "A-1", "", "P", 55], [2, "A-2", "", "A", "AB"], [3, "A-3", "", "P", 70.5]]))
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(response.json()["rows_imported"], 3)
        self.assertEqual(MarkEntry.objects.get(enrolment=self.enrolments[0]).marks_obtained, 55)
        self.assertTrue(MarkEntry.objects.get(enrolment=self.enrolments[1]).is_absent)
        self.assertEqual(ExamAttendance.objects.get(enrolment=self.enrolments[1]).presence, "absent")

    def test_marks_above_maximum_are_stored_for_the_engine_to_flag(self):
        # Never silently corrected: the engine reports it with the teacher's name.
        response = self.upload(self.sheet([[1, "A-1", "", "P", 95]]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MarkEntry.objects.get(enrolment=self.enrolments[0]).marks_obtained, 95)

    def test_sheet_with_any_bad_row_is_rejected_whole(self):
        response = self.upload(self.sheet([[1, "A-1", "", "P", 50], [9, "", "", "P", 40], [2, "A-2", "", "P", "fifty"]]))
        self.assertEqual(response.status_code, 400)
        messages = {e["column"] for e in response.json()["errors"]}
        self.assertEqual(messages, {"Roll No", "Marks"})
        self.assertFalse(MarkEntry.objects.exists(), "nothing may be written from a rejected sheet")

    def test_admission_number_must_match_roll(self):
        response = self.upload(self.sheet([[1, "A-2", "", "P", 50]]))
        self.assertEqual(response.status_code, 400)

    def test_teacher_of_another_subject_cannot_upload(self):
        response = self.upload(self.sheet([[1, "A-1", "", "P", 50]]), user=self.other_teacher)
        self.assertEqual(response.status_code, 403)

    def test_renamed_non_spreadsheet_is_rejected(self):
        fake = SimpleUploadedFile("marks.xlsx", b"MZ\x90\x00not a workbook")
        self.assertEqual(self.upload(fake).status_code, 400)

    def test_published_exam_is_locked(self):
        Exam.objects.filter(pk=self.exam.pk).update(status=Exam.Status.PUBLISHED)
        response = self.upload(self.sheet([[1, "A-1", "", "P", 50]]))
        self.assertEqual(response.status_code, 409)

    def test_formula_text_is_neutralised_in_downloads(self):
        self.assertEqual(safe_cell("=HYPERLINK(\"http://x\")"), "'=HYPERLINK(\"http://x\")")
        self.assertEqual(safe_cell("Asha"), "Asha")
        self.assertEqual(safe_cell(-5), -5)
