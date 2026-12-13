"""Only the principal reaches the office screens; three roles exist."""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.schools.models import School

User = get_user_model()
PASSWORD = "x-12345678ab"
OFFICE_URLS = (
    "/api/students/",
    "/api/enrolments/",
    "/api/dashboard/",
    "/api/exams/",
    "/api/results/",
    "/api/discrepancies/",
    "/api/teaching/",
    "/api/documents/projects/",
)


class RoleAccessTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name="Alpha", code="alpha")
        make = User.objects.create_staff_user
        cls.teacher = make(school=cls.school, role=Role.TEACHER, short_username="t", password=PASSWORD)
        cls.student = make(school=cls.school, role=Role.STUDENT, short_username="s", password=PASSWORD)

    def test_there_are_exactly_three_roles(self):
        self.assertEqual(Role.values, ["principal", "teacher", "student"])

    def test_teachers_and_students_cannot_read_office_endpoints(self):
        for user in (self.teacher, self.student):
            self.client.force_authenticate(user)
            for url in OFFICE_URLS:
                self.assertEqual(self.client.get(url).status_code, 403, (user.role, url))
