"""API security tests. Each test names the attack it guards against."""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, Section, Student

User = get_user_model()
PASSWORD = "correct-horse-battery"


def make_school_with_data(code):
    from apps.schools.models import School

    school = School.objects.create(name=f"{code.title()} School", code=code)
    year = AcademicYear.objects.create(
        school=school, name="2025-26", start_date="2025-04-01", end_date="2026-03-31",
        is_current=True,
    )
    level = ClassLevel.objects.create(school=school, number=7)
    section = Section.objects.create(school=school, class_level=level, name="A")
    student = Student.objects.create(
        school=school, admission_number=f"{code}-001", first_name="Test"
    )
    return school, year, section, student


class ApiSecurityTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school_a, cls.year_a, cls.section_a, cls.student_a = make_school_with_data("alpha")
        cls.school_b, cls.year_b, cls.section_b, cls.student_b = make_school_with_data("beta")

        cls.principal_a = User.objects.create_staff_user(
            school=cls.school_a, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD
        )
        cls.teacher_a = User.objects.create_staff_user(
            school=cls.school_a,
            role=Role.TEACHER,
            short_username="teacher",
            password=PASSWORD,
        )

    def setUp(self):
        cache.clear()  # resets the login throttle between tests


class AuthenticationTests(ApiSecurityTestCase):
    def test_anonymous_requests_are_rejected(self):
        response = self.client.get("/api/students/")
        self.assertEqual(response.status_code, 403)

    def test_user_without_a_school_is_denied(self):
        # A tenant-less account must never fall through to "see everything".
        orphan = User.objects.create_user(username="orphan", password=PASSWORD, school=None)
        self.client.force_authenticate(orphan)
        self.assertEqual(self.client.get("/api/students/").status_code, 403)

    def test_login_starts_a_session_without_exposing_a_token(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/session/")
        token = client.cookies["csrftoken"].value

        response = client.post(
            "/api/auth/login/",
            {"username": self.principal_a.username, "password": PASSWORD},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["school"]["code"], "alpha")
        self.assertNotIn("token", response.json())
        self.assertTrue(client.cookies["sessionid"]["httponly"])

    def test_login_without_csrf_token_is_rejected(self):
        # Login CSRF: a hostile page must not be able to sign a victim in.
        client = APIClient(enforce_csrf_checks=True)
        response = client.post(
            "/api/auth/login/",
            {"username": self.principal_a.username, "password": PASSWORD},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_wrong_username_and_wrong_password_look_identical(self):
        # Username enumeration: the response must not reveal which part failed.
        wrong_password = self.client.post(
            "/api/auth/login/",
            {"username": self.principal_a.username, "password": "nope-nope-nope"},
            format="json",
        )
        unknown_user = self.client.post(
            "/api/auth/login/",
            {"username": "alpha.nobody", "password": "nope-nope-nope"},
            format="json",
        )
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        self.assertEqual(wrong_password.json(), unknown_user.json())

    def test_failed_login_is_audited(self):
        self.client.post(
            "/api/auth/login/",
            {"username": self.principal_a.username, "password": "nope-nope-nope"},
            format="json",
        )
        self.assertTrue(
            AuditLog.objects.filter(
                school=self.school_a, action=AuditLog.Action.LOGIN_FAILED
            ).exists()
        )

    def test_repeated_login_attempts_are_throttled(self):
        # Brute force: guessing must be rate limited.
        statuses = [
            self.client.post(
                "/api/auth/login/",
                {"username": self.principal_a.username, "password": f"guess-{i}-xxxxx"},
                format="json",
            ).status_code
            for i in range(12)
        ]
        self.assertIn(429, statuses)

    def test_unsafe_requests_need_csrf_once_logged_in(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.principal_a)
        response = client.post(
            "/api/students/",
            {"admission_number": "alpha-002", "first_name": "New"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)


class TenantIsolationTests(ApiSecurityTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.principal_a)

    def test_list_shows_only_own_school(self):
        response = self.client.get("/api/students/")
        ids = {row["id"] for row in response.json()["results"]}
        self.assertIn(self.student_a.pk, ids)
        self.assertNotIn(self.student_b.pk, ids)

    def test_other_schools_record_is_not_found_by_id(self):
        # IDOR: guessing another school's primary key must reveal nothing,
        # not even that the row exists.
        response = self.client.get(f"/api/students/{self.student_b.pk}/")
        self.assertEqual(response.status_code, 404)

    def test_cannot_update_other_schools_record(self):
        response = self.client.patch(
            f"/api/students/{self.student_b.pk}/", {"first_name": "Hacked"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.student_b.refresh_from_db()
        self.assertEqual(self.student_b.first_name, "Test")

    def test_school_in_payload_is_ignored(self):
        # Mass assignment: a client-supplied school must not be honoured.
        response = self.client.post(
            "/api/students/",
            {"admission_number": "x-1", "first_name": "Sneaky", "school": self.school_b.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        created = Student.objects.get(pk=response.json()["id"])
        self.assertEqual(created.school, self.school_a)

    def test_cannot_link_to_another_schools_record(self):
        # Cross-tenant reference: an enrolment in our school must not be able
        # to point at another school's student or section.
        response = self.client.post(
            "/api/enrolments/",
            {
                "student": self.student_b.pk,
                "academic_year": self.year_a.pk,
                "section": self.section_a.pk,
                "roll_number": 1,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("student", response.json())
        self.assertFalse(Enrolment.objects.filter(student=self.student_b).exists())


class AuthorisationTests(ApiSecurityTestCase):
    def test_teacher_cannot_read_or_create_students(self):
        self.client.force_authenticate(self.teacher_a)
        self.assertEqual(self.client.get("/api/students/").status_code, 403)
        response = self.client.post(
            "/api/students/", {"admission_number": "t-1", "first_name": "X"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_students_cannot_be_deleted_even_by_the_principal(self):
        # Deleting would cascade into marks history; deactivation is the path.
        self.client.force_authenticate(self.principal_a)
        response = self.client.delete(f"/api/students/{self.student_a.pk}/")
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Student.objects.filter(pk=self.student_a.pk).exists())

    def test_duplicate_record_returns_400_not_500(self):
        self.client.force_authenticate(self.principal_a)
        response = self.client.post(
            "/api/students/",
            {"admission_number": self.student_a.admission_number, "first_name": "Dup"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
