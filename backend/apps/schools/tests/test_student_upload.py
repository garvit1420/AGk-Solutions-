"""Student sheet template and bulk-upload tests."""

import io
from datetime import date

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.ingestion.models import UploadBatch
from apps.ingestion.sheets import build_workbook
from apps.schools.importer import HEADERS
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"


def row(admission, first, last="Sharma", gender="M", dob="12/05/2014", klass=7, section="A",
        roll=None, guardian="Ramesh", phone="9876543210", email="p@example.com"):
    return [admission, first, last, gender, dob, klass, section, roll, guardian, phone, email]


class StudentUploadTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        cls.principal = User.objects.create_staff_user(school=s, role=Role.PRINCIPAL, short_username="p", password=PASSWORD)
        cls.teacher = User.objects.create_staff_user(school=s, role=Role.SUBJECT_TEACHER, short_username="t", password=PASSWORD)
        cls.accountant = User.objects.create_staff_user(school=s, role=Role.ACCOUNTANT, short_username="a", password=PASSWORD)

    def setUp(self):
        cache.clear()  # resets the upload throttle between tests

    def sheet(self, rows, name="students.xlsx", headers=HEADERS):
        return SimpleUploadedFile(name, build_workbook("s", headers, rows), content_type="application/octet-stream")

    def upload(self, file, user=None):
        self.client.force_authenticate(user or self.principal)
        return self.client.post("/api/students/upload/", {"file": file}, format="multipart")

    def test_template_has_the_expected_headings(self):
        self.client.force_authenticate(self.principal)
        response = self.client.get("/api/students/template/")
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
        self.assertEqual([c.value for c in sheet[1]], HEADERS)

    def test_valid_sheet_creates_students_class_section_and_enrolments(self):
        response = self.upload(self.sheet([row("1001", "Aarav"), row("1002", "Diya", gender="F")]))
        self.assertEqual(response.status_code, 200, response.json())
        body = response.json()
        self.assertEqual(body["rows_imported"], 2)
        self.assertEqual((body["classes_created"], body["sections_created"]), (1, 1))

        aarav = Student.objects.get(school=self.school, admission_number="1001")
        self.assertEqual(aarav.gender, "male")
        self.assertEqual(aarav.date_of_birth, date(2014, 5, 12))
        enrolment = Enrolment.objects.get(student=aarav)
        self.assertEqual(str(enrolment.section), "Semester 7 - A")
        self.assertEqual(enrolment.academic_year, self.year)
        self.assertEqual(
            sorted(Enrolment.objects.values_list("roll_number", flat=True)), [1, 2],
            "blank roll numbers are numbered in order",
        )
        self.assertEqual(UploadBatch.objects.get().status, UploadBatch.Status.COMPLETED)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.STUDENTS_IMPORTED).exists())

    def test_numeric_admission_and_phone_cells_from_excel_are_accepted(self):
        response = self.upload(self.sheet([row(1001, "Aarav", phone=9876543210, klass="Class 7", roll=5.0)]))
        self.assertEqual(response.status_code, 200, response.json())
        student = Student.objects.get(admission_number="1001")
        self.assertEqual(student.guardian_phone, "9876543210")
        self.assertEqual(Enrolment.objects.get(student=student).roll_number, 5)

    def test_automatic_roll_never_takes_one_a_later_row_asked_for(self):
        response = self.upload(self.sheet([row("1", "A"), row("2", "B", roll=1)]))
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(Enrolment.objects.get(student__admission_number="2").roll_number, 1)
        self.assertEqual(Enrolment.objects.get(student__admission_number="1").roll_number, 2)

    def test_new_students_continue_after_existing_roll_numbers(self):
        self.upload(self.sheet([row("1", "A"), row("2", "B")]))
        response = self.upload(self.sheet([row("3", "C")], name="more.xlsx"))
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(Enrolment.objects.get(student__admission_number="3").roll_number, 3)
        self.assertEqual(Section.objects.count(), 1)
        self.assertEqual(ClassLevel.objects.count(), 1)

    def test_any_bad_row_rejects_the_whole_sheet_and_reports_every_problem(self):
        response = self.upload(
            self.sheet(
                [
                    row("1", "Good"),
                    row("2", "", klass=7),                 # no first name
                    row("3", "BadClass", klass=15),        # class out of range
                    row("4", "BadPhone", phone="12345"),   # invalid phone
                    row("5", "BadDate", dob="31/02/2014"), # impossible date
                    row("6", "BadMail", email="nope"),     # invalid email
                    row("1", "Dupe"),                      # repeated admission no.
                ]
            )
        )
        self.assertEqual(response.status_code, 400)
        columns = {(e["row"], e["column"]) for e in response.json()["errors"]}
        self.assertEqual(
            columns,
            {(3, "First Name"), (4, "Semester"), (5, "Guardian Phone"), (6, "Date of Birth"),
             (7, "Guardian Email"), (8, "Admission No")},
        )
        self.assertFalse(Student.objects.exists(), "nothing may be written from a rejected sheet")
        self.assertFalse(ClassLevel.objects.exists())
        self.assertEqual(UploadBatch.objects.get().status, UploadBatch.Status.FAILED)

    def test_existing_admission_number_is_rejected(self):
        Student.objects.create(school=self.school, admission_number="1001", first_name="Old")
        response = self.upload(self.sheet([row("1001", "New")]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["column"], "Admission No")
        self.assertEqual(Student.objects.count(), 1)

    def test_duplicate_roll_number_in_the_same_section_is_rejected(self):
        response = self.upload(self.sheet([row("1", "A", roll=4), row("2", "B", roll=4)]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["column"], "Roll No")

    def test_same_roll_number_in_different_sections_is_fine(self):
        response = self.upload(self.sheet([row("1", "A", roll=4), row("2", "B", section="B", roll=4)]))
        self.assertEqual(response.status_code, 200, response.json())

    def test_missing_required_column_is_reported(self):
        response = self.upload(self.sheet([["1001", "Aarav"]], headers=["Admission No", "First Name"]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("Semester", response.json()["errors"][0]["column"])

    def test_school_without_a_current_year_gets_a_clear_message(self):
        AcademicYear.objects.update(is_current=False)
        response = self.upload(self.sheet([row("1", "A")]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("academic year", response.json()["detail"])

    def test_only_principal_and_admin_may_upload_or_download_the_template(self):
        for user in (self.teacher, self.accountant):
            self.assertEqual(self.upload(self.sheet([row("1", "A")]), user=user).status_code, 403)
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/students/template/").status_code, 403)
        self.assertFalse(Student.objects.exists())

    def test_renamed_non_spreadsheet_is_rejected(self):
        fake = SimpleUploadedFile("students.xlsx", b"MZ\x90\x00not a workbook")
        self.assertEqual(self.upload(fake).status_code, 400)

    def test_students_land_in_the_uploaders_school_only(self):
        other = School.objects.create(name="Beta", code="beta")
        Student.objects.create(school=other, admission_number="1001", first_name="Elsewhere")
        # The same admission number is allowed in a different school.
        response = self.upload(self.sheet([row("1001", "Here")]))
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(Student.objects.filter(school=self.school).count(), 1)
        self.assertEqual(Student.objects.filter(school=other).count(), 1)
