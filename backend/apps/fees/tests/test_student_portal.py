"""A student's own login: sees and pays only their own fees."""

from django.contrib.auth import get_user_model

from apps.accounts.constants import Role
from apps.fees.models import ExamEligibility, PaymentReceipt
from apps.fees.tests.test_parent_portal import ParentFixtures

User = get_user_model()


class StudentPortalTests(ParentFixtures):
    def create_student_logins(self):
        self.client.force_authenticate(self.principal)
        return self.client.post("/api/students-login/create/", {}, format="json")

    def login_as_student(self, admission="1001"):
        body = self.create_student_logins().json()
        mine = next(x for x in body["logins"] if x["username"] == {"1001": "alpha.aarav", "1002": "alpha.diya"}[admission])
        student = User.objects.get(username=mine["username"])
        student.must_change_password = False
        student.save(update_fields=["must_change_password"])
        self.client.force_authenticate(student)
        return student, mine

    def test_logins_are_created_for_every_student_and_only_once(self):
        r = self.create_student_logins()
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body["created"], 4)
        row = next(x for x in body["logins"] if x["username"] == "alpha.aarav")
        self.assertEqual(row["password"], "1", "the roll number is the starting password")
        user = User.objects.get(username="alpha.aarav")
        self.assertEqual(user.role, Role.STUDENT)
        self.assertTrue(user.check_password("1"))
        self.assertTrue(user.must_change_password)
        self.assertEqual(self.create_student_logins().json()["created"], 0, "never re-issued")

    def test_only_principal_or_admin_can_create_student_logins(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.post("/api/students-login/create/", {}, format="json").status_code, 403)

    def test_student_sees_only_their_own_record_and_fees(self):
        self.login_as_student("1001")
        body = self.client.get("/api/parent/children/").json()
        self.assertEqual([c["name"] for c in body["children"]], ["Aarav"])
        self.assertEqual(body["children"][0]["outstanding"], "5000.00")

    def test_student_must_change_the_temporary_password_first(self):
        body = self.create_student_logins().json()
        mine = next(x for x in body["logins"] if x["username"] == "alpha.aarav")
        self.client.force_authenticate(User.objects.get(username=mine["username"]))
        self.assertEqual(self.client.get("/api/parent/children/").status_code, 403)

    def test_student_can_pay_their_own_fees_but_not_a_classmates(self):
        self.login_as_student("1001")
        r = self.client.post("/api/parent/pay/", {"enrolment": self.aarav_en.pk, "amount": "5000.00"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(PaymentReceipt.objects.get().enrolment, self.aarav_en)
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.ELIGIBLE)
        other = self.client.post("/api/parent/pay/", {"enrolment": self.diya_en.pk}, format="json")
        self.assertEqual(other.status_code, 404, "a sibling's fees are not reachable")

    def test_student_cannot_use_staff_screens(self):
        self.login_as_student("1001")
        self.assertEqual(self.client.get("/api/students/").status_code, 403)
        self.assertEqual(self.client.post("/api/students-login/create/", {}, format="json").status_code, 403)
