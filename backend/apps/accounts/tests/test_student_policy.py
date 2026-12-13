"""Students cannot change their password; the office resets it."""

import io
import re

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.exams.tests.college import PASSWORD, build_college, make_user


class StudentPasswordPolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.student = cls.students[0].user

    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # the request throttle is not what is under test
        self.client = APIClient()

    def login(self, username, password):
        return self.client.post("/api/auth/login/", {"username": username, "password": password}, format="json")

    def change(self, user):
        self.client.force_authenticate(user)
        body = {"current_password": PASSWORD, "new_password": "A-long-new-pass-42"}
        return self.client.post("/api/auth/change-password/", body, format="json")

    def test_a_student_cannot_change_their_password(self):
        self.assertEqual(self.change(self.student).status_code, 403)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(PASSWORD))

    def test_a_teacher_still_can(self):
        self.assertEqual(self.change(self.teacher).status_code, 200)

    def test_repeated_failures_lock_the_name_even_for_the_right_password(self):
        for _ in range(5):
            self.assertEqual(self.login(self.student.username, "wrong").status_code, 401)
        self.assertEqual(self.login(self.student.username, PASSWORD).status_code, 429)

    def test_unknown_names_lock_the_same_way(self):
        for _ in range(5):
            self.login("nobody.here", "wrong")
        self.assertEqual(self.login("nobody.here", "wrong").status_code, 429)

    def test_success_forgets_earlier_failures(self):
        for _ in range(4):
            self.login(self.student.username, "wrong")
        self.assertEqual(self.login(self.student.username, PASSWORD).status_code, 200)
        self.client.logout()
        for _ in range(4):
            self.assertEqual(self.login(self.student.username, "wrong").status_code, 401)

    def test_reset_command_sets_a_new_password_unlocks_and_is_audited(self):
        for _ in range(5):
            self.login(self.student.username, "wrong")
        out = io.StringIO()
        call_command("reset_student_password", self.student.username, stdout=out)
        password = re.search(r": (\S+)\s*$", out.getvalue()).group(1)
        self.assertEqual(len(password), 10)
        self.assertEqual(self.login(self.student.username, password).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.PASSWORD_RESET).exists())

    def test_reset_is_for_students_only(self):
        from django.core.management.base import CommandError

        make_user(self.school, "tc.principal", Role.PRINCIPAL)
        with self.assertRaises(CommandError):
            call_command("reset_student_password", "tc.principal", stdout=io.StringIO())
