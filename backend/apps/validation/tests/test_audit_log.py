from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.exams.tests.college import PASSWORD, build_college, enter, make_user


class AuditLogTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.principal = make_user(cls.school, "tc.principal", Role.PRINCIPAL)

    def test_principal_sees_who_logged_in_and_which_marks_were_entered(self):
        self.client.post("/api/auth/login/", {"username": self.teacher.username, "password": PASSWORD})
        self.client.logout()
        enter(self.teacher, self.ds_mid, self.students[:1], [18])

        self.client.force_authenticate(self.principal)
        rows = self.client.get("/api/audit/?role=teacher").json()["results"]

        self.assertIn("logged_in", [r["action"] for r in rows])
        upload = next(r for r in rows if r["action"] == "marks_uploaded")
        self.assertEqual(upload["details"], [f"{self.students[0].full_name}: 18"])

    def test_only_the_principal_may_read_it(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get("/api/audit/").status_code, 403)
