"""Regression tests for bugs found in review. Each test names the bug it pins."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.academics.models import GradeBand, GradeScale, Subject
from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()


class RegressionTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name="Alpha School", code="alpha")
        cls.past = AcademicYear.objects.create(
            school=cls.school, name="2024-25", start_date="2024-04-01", end_date="2025-03-31"
        )
        cls.current = AcademicYear.objects.create(
            school=cls.school, name="2025-26", start_date="2025-04-01", end_date="2026-03-31",
            is_current=True,
        )
        cls.level = ClassLevel.objects.create(school=cls.school, number=7)
        cls.section = Section.objects.create(school=cls.school, class_level=cls.level, name="A")
        cls.admin = User.objects.create_staff_user(
            school=cls.school, role=Role.ADMIN, short_username="admin", password="x-12345678ab"
        )

    def enrol(self, admission, year, status=Enrolment.Status.ACTIVE, roll=1):
        student = Student.objects.create(
            school=self.school, admission_number=admission, first_name="Kid"
        )
        return Enrolment.objects.create(
            school=self.school, student=student, academic_year=year,
            section=self.section, roll_number=roll, status=status,
        )

    def test_fractional_score_between_bands_still_gets_a_grade(self):
        # Bug: 90.5% fell between 81-90 and 91-100 and received no grade.
        scale = GradeScale.objects.create(school=self.school, name="CBSE")
        for grade, low, high in (("A1", 91, 100), ("A2", 81, 90), ("E", 0, 32)):
            GradeBand.objects.create(
                school=self.school, grade_scale=scale, grade=grade,
                min_percent=low, max_percent=high,
            )
        self.assertEqual(scale.grade_for(Decimal("90.5")), "A2")
        self.assertEqual(scale.grade_for(Decimal("90.99")), "A2")
        self.assertEqual(scale.grade_for(91), "A1")
        self.assertEqual(scale.grade_for(100), "A1")
        self.assertEqual(scale.grade_for(0), "E")
        self.assertIsNone(scale.grade_for(Decimal("100.01")))
        self.assertIsNone(scale.grade_for(-1))

    def test_section_count_includes_only_current_active_students(self):
        # Bug: the count included last year's students and students who left.
        self.enrol("past-1", self.past, roll=1)
        self.enrol("left-1", self.current, status=Enrolment.Status.WITHDRAWN, roll=2)
        self.enrol("now-1", self.current, roll=3)
        self.client.force_authenticate(self.admin)
        rows = self.client.get("/api/sections/").json()["results"]
        self.assertEqual(rows[0]["student_count"], 1)

    def test_school_with_students_can_be_deleted(self):
        # Bug: a PROTECT rule on Enrolment.section made deleting a whole
        # school fail as soon as it had any enrolments.
        self.enrol("del-1", self.current)
        self.school.delete()
        self.assertFalse(School.objects.filter(pk=self.school.pk).exists())

    def test_section_with_students_cannot_be_deleted_on_its_own(self):
        # The protection that rule was meant to give must still hold.
        from django.db.models import RestrictedError

        self.enrol("keep-1", self.current)
        with self.assertRaises(RestrictedError):
            self.section.delete()

    def test_no_school_record_can_be_deleted_through_the_api(self):
        # Bug: years, classes and subjects could be deleted, cascading into
        # every enrolment, exam and mark beneath them.
        subject = Subject.objects.create(
            school=self.school, class_level=self.level, name="Maths", code="MATH"
        )
        self.client.force_authenticate(self.admin)
        for url in (
            f"/api/academic-years/{self.current.pk}/",
            f"/api/class-levels/{self.level.pk}/",
            f"/api/sections/{self.section.pk}/",
            f"/api/subjects/{subject.pk}/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertTrue(AcademicYear.objects.filter(pk=self.current.pk).exists())

    def test_username_without_latin_characters_is_rejected(self):
        # Bug: slugify("राम") is "", which produced the username "alpha.".
        with self.assertRaises(ValueError):
            User.objects.create_staff_user(
                school=self.school, role=Role.SUBJECT_TEACHER,
                short_username="राम", password="x-12345678ab",
            )

    def test_audit_entries_cannot_be_deleted(self):
        entry = AuditLog.objects.create(
            school=self.school, action=AuditLog.Action.LOGIN_FAILED, summary="x"
        )
        with self.assertRaises(ValueError):
            entry.delete()

    def test_audit_ip_ignores_spoofable_forwarded_header(self):
        self.client.post(
            "/api/auth/login/",
            {"username": self.admin.username, "password": "wrong-password"},
            format="json",
            HTTP_X_FORWARDED_FOR="6.6.6.6",
            REMOTE_ADDR="10.0.0.5",
        )
        entry = AuditLog.objects.get(action=AuditLog.Action.LOGIN_FAILED)
        self.assertEqual(entry.ip_address, "10.0.0.5")
