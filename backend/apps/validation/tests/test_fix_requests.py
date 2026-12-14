from decimal import Decimal

from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.exams.models import MarkEntry
from apps.exams.tests.college import build_college, enter, make_user
from apps.validation.engine import run_validation


class FixRequestTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.principal = make_user(cls.school, "tc.principal", Role.PRINCIPAL)
        enter(cls.teacher, cls.ds_mid, cls.students, [18, 18, 18, 21, 24])

    def setUp(self):
        self.mark = MarkEntry.objects.filter(exam=self.ds_mid).first()
        MarkEntry.objects.filter(pk=self.mark.pk).update(marks_obtained=Decimal("99"))
        run_validation(self.school, self.term, self.principal)

    def send(self):
        self.client.force_authenticate(self.principal)
        return self.client.post("/api/fix-requests/", {"term": self.term.pk, "teacher": self.teacher.pk})

    def mine(self):
        self.client.force_authenticate(self.teacher)
        return self.client.get("/api/fix-requests/mine/").json()

    def test_teacher_is_told_fixes_and_the_principal_hears_back(self):
        sent = self.send()
        self.assertEqual(sent.status_code, 200, sent.content)
        request = self.mine()["results"][0]
        self.assertEqual(len(request["items"]), sent.json()["asked"])

        check = f"/api/fix-requests/{request['id']}/check/"
        self.assertFalse(self.client.post(check).json()["notified"])

        MarkEntry.objects.filter(pk=self.mark.pk).update(marks_obtained=Decimal("20"))
        answer = self.client.post(check).json()
        self.assertTrue(answer["notified"])

        self.client.force_authenticate(self.principal)
        updates = self.client.get("/api/fix-requests/updates/").json()
        self.assertEqual(updates["unseen"], 1)
        self.assertEqual(updates["results"][0]["remaining"], answer["remaining"])
        self.client.post("/api/fix-requests/updates/")
        self.assertEqual(self.client.get("/api/fix-requests/updates/").json()["unseen"], 0)

    def test_only_the_teacher_asked_can_see_or_answer(self):
        pk = self.send().json()["id"]
        self.client.force_authenticate(self.ece_teacher)
        self.assertEqual(self.client.get("/api/fix-requests/mine/").json()["results"], [])
        self.assertEqual(self.client.post(f"/api/fix-requests/{pk}/check/").status_code, 404)
        self.assertEqual(self.client.post("/api/fix-requests/", {}).status_code, 403)
