"""Tenant isolation tests.

Isolation is the one property of this system that must never regress: one
school's staff must not be able to read or write another school's records.
These tests exist so a future change that breaks that fails loudly.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase

from apps.accounts.constants import Role
from apps.core.tenancy import school_of
from apps.schools.models import ClassLevel, School, Student

User = get_user_model()


class TenantScopingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school_a = School.objects.create(name="Alpha School", code="alpha")
        cls.school_b = School.objects.create(name="Beta School", code="beta")

        cls.student_a = Student.objects.create(
            school=cls.school_a, admission_number="A-1", first_name="Asha"
        )
        cls.student_b = Student.objects.create(
            school=cls.school_b, admission_number="B-1", first_name="Bilal"
        )

    def test_for_school_returns_only_that_schools_rows(self):
        visible = Student.objects.for_school(self.school_a)
        self.assertIn(self.student_a, visible)
        self.assertNotIn(self.student_b, visible)

    def test_for_school_fails_closed_without_a_school(self):
        # The important case: a lost school context must leak nothing.
        self.assertEqual(Student.objects.for_school(None).count(), 0)

    def test_duplicate_codes_are_allowed_across_schools(self):
        # Uniqueness is per school, so two schools can each have a "Class 7"
        # without colliding.
        ClassLevel.objects.create(school=self.school_a, number=7)
        ClassLevel.objects.create(school=self.school_b, number=7)
        self.assertEqual(ClassLevel.objects.for_school(self.school_a).count(), 1)
        self.assertEqual(ClassLevel.objects.for_school(self.school_b).count(), 1)


class SchoolOfTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name="Alpha School", code="alpha")
        cls.other = School.objects.create(name="Beta School", code="beta")
        cls.user = User.objects.create_staff_user(
            school=cls.school,
            role=Role.CLASS_TEACHER,
            short_username="ct",
            password="alpha-pass-12345",
        )

    def test_school_comes_from_the_authenticated_user(self):
        request = RequestFactory().get("/")
        request.user = self.user
        self.assertEqual(school_of(request), self.school)

    def test_anonymous_request_has_no_school(self):
        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        self.assertIsNone(school_of(request))

    def test_request_without_a_user_has_no_school(self):
        self.assertIsNone(school_of(RequestFactory().get("/")))

    def test_request_parameters_cannot_choose_the_school(self):
        # A user editing the URL or headers must not be able to switch tenant.
        request = RequestFactory().get(
            "/",
            {"school": self.other.pk, "school_id": self.other.pk},
            HTTP_X_SCHOOL_ID=str(self.other.pk),
        )
        request.user = self.user
        self.assertEqual(school_of(request), self.school)


class UserModelTests(TestCase):
    def test_passwords_are_hashed_with_argon2(self):
        school = School.objects.create(name="Alpha School", code="alpha")
        password = "alpha-pass-12345"
        user = User.objects.create_staff_user(
            school=school, role=Role.CLASS_TEACHER, short_username="ct", password=password
        )
        self.assertNotIn(password, user.password)
        self.assertTrue(user.password.startswith("argon2"))

    def test_usernames_are_namespaced_by_school_code(self):
        school_a = School.objects.create(name="Alpha School", code="alpha")
        school_b = School.objects.create(name="Beta School", code="beta")
        a = User.objects.create_staff_user(
            school=school_a, role=Role.SUBJECT_TEACHER, short_username="rkumar", password="x-12345678"
        )
        b = User.objects.create_staff_user(
            school=school_b, role=Role.SUBJECT_TEACHER, short_username="rkumar", password="x-12345678"
        )
        self.assertEqual(a.username, "alpha.rkumar")
        self.assertEqual(b.username, "beta.rkumar")
