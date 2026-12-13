"""Parent logins, the parent fee portal and the principal's payment feed."""

from django.test import override_settings

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.academics.models import ExamScheme, GradeScale, Term
from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.fees.models import ExamEligibility, FeeDemand, Payment, PaymentReceipt
from apps.fees.services import compute_eligibility
from apps.schools.models import (
    AcademicYear,
    ClassLevel,
    Enrolment,
    GuardianLink,
    School,
    Section,
    Student,
)

User = get_user_model()
PASSWORD = "x-12345678ab"
NEW_PASSWORD = "A-brand-new-pass-77"


# Fees and attendance are switched off for the college model; these test the legacy features.
@override_settings(FEATURE_FEES=True, FEATURE_ATTENDANCE=True)
class ParentFixtures(APITestCase):
    """A school with families, fees and parent-login helpers. No tests of its own."""

    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        level = ClassLevel.objects.create(school=s, number=10)
        cls.section = Section.objects.create(school=s, class_level=level, name="A")
        scale = GradeScale.objects.create(school=s, name="G")
        scheme = ExamScheme.objects.create(school=s, name="S", academic_year=year, grade_scale=scale)
        scheme.class_levels.add(level)
        cls.term = Term.objects.create(
            school=s, exam_scheme=scheme, name="Term 1", weight_percent=100, starts_on="2026-09-01"
        )

        def student(adm, name, phone, roll):
            st = Student.objects.create(
                school=s, admission_number=adm, first_name=name, guardian_name=f"Parent of {name}",
                guardian_phone=phone,
            )
            en = Enrolment.objects.create(school=s, student=st, academic_year=year, section=cls.section, roll_number=roll)
            FeeDemand.objects.create(school=s, academic_year=year, enrolment=en, label="Tuition", amount_due=3000, due_date="2026-04-10")
            FeeDemand.objects.create(school=s, academic_year=year, enrolment=en, label="Exam fee", amount_due=2000, due_date="2026-08-10")
            return st, en

        cls.aarav, cls.aarav_en = student("1001", "Aarav", "9876543210", 1)
        cls.diya, cls.diya_en = student("1002", "Diya", "9876543210", 2)  # Aarav's sibling
        cls.kabir, cls.kabir_en = student("1003", "Kabir", "9123456780", 3)  # another family
        cls.nophone, _ = student("1004", "Nophone", "", 4)
        compute_eligibility(s, cls.term)

        mk = lambda role, name: User.objects.create_staff_user(  # noqa: E731
            school=s, role=role, short_username=name, password=PASSWORD
        )
        cls.principal = mk(Role.PRINCIPAL, "principal")
        cls.admin = mk(Role.ADMIN, "admin")
        cls.accountant = mk(Role.ACCOUNTANT, "acct")
        cls.teacher = mk(Role.SUBJECT_TEACHER, "teacher")

    def setUp(self):
        cache.clear()  # resets the upload/payment throttles between tests

    # --- helpers -----------------------------------------------------------

    def create_logins(self, user=None):
        self.client.force_authenticate(user or self.principal)
        return self.client.post("/api/parents/create-logins/", {}, format="json")

    def login_as_parent(self, phone="9876543210", change_password=True):
        """Creates the logins, then returns the parent's user after a real sign-in."""
        body = self.create_logins().json()
        mine = next(x for x in body["logins"] if x["phone"] == phone)
        self.client.force_authenticate(None)
        self.client.get("/api/auth/session/")  # seeds the CSRF cookie
        parent = User.objects.get(username=mine["username"])
        self.client.force_authenticate(parent)
        if change_password:
            parent.must_change_password = False
            parent.save(update_fields=["must_change_password"])
        return parent, mine

    def eligibility(self, enrolment):
        return ExamEligibility.objects.get(enrolment=enrolment, term=self.term)


class ParentPortalTests(ParentFixtures):
    # --- creating parent logins -----------------------------------------------

    def test_logins_are_created_once_per_guardian_phone_and_siblings_share_one(self):
        body = self.create_logins().json()
        self.assertEqual(body["created"], 2, "two phones: the sibling pair and Kabir's family")
        self.assertEqual(GuardianLink.objects.count(), 3)
        shared = next(x for x in body["logins"] if x["phone"] == "9876543210")
        self.assertEqual(sorted(shared["children"]), ["Aarav", "Diya"])
        self.assertEqual(shared["username"], "alpha.p9876543210")
        self.assertEqual(len(shared["password"]), 10)
        self.assertEqual(body["no_phone"], 1, "a student with no guardian phone is reported, not guessed")

    def test_parent_login_starts_with_a_temporary_password_that_works_and_must_be_changed(self):
        body = self.create_logins().json()
        mine = body["logins"][0]
        parent = User.objects.get(username=mine["username"])
        self.assertEqual(parent.role, Role.PARENT)
        self.assertTrue(parent.must_change_password)
        self.assertTrue(parent.check_password(mine["password"]))
        self.assertNotEqual(parent.password, mine["password"], "stored hashed, never in plain text")

    def test_running_it_again_does_not_reissue_or_reset_anything(self):
        first = self.create_logins().json()
        again = self.create_logins().json()
        self.assertEqual(again["created"], 0)
        self.assertEqual(User.objects.filter(role=Role.PARENT).count(), 2)
        self.assertTrue(User.objects.get(username=first["logins"][0]["username"]).check_password(first["logins"][0]["password"]))

    def test_a_new_sibling_is_added_to_the_existing_login_without_a_new_password(self):
        self.create_logins()
        newcomer = Student.objects.create(
            school=self.school, admission_number="1005", first_name="Eshaan", guardian_phone="9876543210"
        )
        body = self.create_logins().json()
        self.assertEqual(body["created"], 1)
        self.assertFalse(body["logins"][0]["is_new"])
        self.assertIsNone(body["logins"][0]["password"])
        self.assertTrue(GuardianLink.objects.filter(student=newcomer).exists())

    def test_only_principal_and_admin_can_create_parent_logins(self):
        for user in (self.teacher, self.accountant):
            self.assertEqual(self.create_logins(user).status_code, 403)
        self.assertEqual(self.create_logins(self.admin).status_code, 200)

    def test_creating_logins_is_audited_without_recording_any_password(self):
        self.create_logins()
        entry = AuditLog.objects.get(action=AuditLog.Action.PARENT_LOGINS_CREATED)
        self.assertNotIn("password", str(entry.after).lower())

    # --- the password change ---------------------------------------------------

    def test_parent_cannot_use_the_portal_until_the_temporary_password_is_changed(self):
        parent, _ = self.login_as_parent(change_password=False)
        self.assertEqual(self.client.get("/api/parent/children/").status_code, 403)

        response = self.client.post(
            "/api/auth/change-password/",
            {"current_password": _["password"], "new_password": NEW_PASSWORD},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.json())
        self.assertEqual(self.client.get("/api/parent/children/").status_code, 200)
        parent.refresh_from_db()
        self.assertFalse(parent.must_change_password)
        self.assertTrue(parent.check_password(NEW_PASSWORD))

    def test_password_change_rejects_wrong_current_weak_and_unchanged_passwords(self):
        parent, mine = self.login_as_parent(change_password=False)
        url = "/api/auth/change-password/"
        post = lambda cur, new: self.client.post(url, {"current_password": cur, "new_password": new}, format="json")  # noqa: E731
        self.assertEqual(post("wrong-password", NEW_PASSWORD).status_code, 400)
        self.assertEqual(post(mine["password"], "short").status_code, 400)
        self.assertEqual(post(mine["password"], "1234567890").status_code, 400, "all-numeric")
        self.assertEqual(post(mine["password"], mine["password"]).status_code, 400)
        parent.refresh_from_db()
        self.assertTrue(parent.must_change_password, "a failed attempt changes nothing")

    # --- what a parent sees ------------------------------------------------------

    def test_parent_sees_only_their_own_children_with_dues(self):
        self.login_as_parent()
        body = self.client.get("/api/parent/children/").json()
        self.assertEqual(sorted(c["name"] for c in body["children"]), ["Aarav", "Diya"])
        aarav = next(c for c in body["children"] if c["name"] == "Aarav")
        self.assertEqual((aarav["due"], aarav["paid"], aarav["outstanding"]), ("5000.00", "0.00", "5000.00"))
        self.assertEqual([d["label"] for d in aarav["demands"]], ["Tuition", "Exam fee"])
        self.assertEqual(aarav["eligibility"][0]["decision"], "blocked")
        self.assertTrue(body["gateway"]["simulated"])

    def test_staff_cannot_use_the_parent_portal(self):
        for user in (self.principal, self.teacher):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/parent/children/").status_code, 403)
            self.assertEqual(self.client.post("/api/parent/pay/", {"enrolment": self.aarav_en.pk}, format="json").status_code, 403)

    def test_parent_cannot_read_any_staff_endpoint_or_other_childrens_records(self):
        """A parent belongs to the school, but must not see its students, guardians' contact
        details, classes or anyone's results."""
        self.login_as_parent()
        staff_only = [
            "/api/students/",
            f"/api/students/{self.kabir.pk}/",
            "/api/enrolments/",
            "/api/sections/",
            "/api/class-levels/",
            "/api/academic-years/",
            "/api/subjects/",
            "/api/grade-scales/",
            "/api/terms/",
            "/api/dashboard/",
            "/api/fees/",
            "/api/exams/",
            "/api/discrepancies/",
            "/api/results/",
            "/api/results/annual/",
            "/api/parents/summary/",
        ]
        for url in staff_only:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post("/api/students/", {"admission_number": "x", "first_name": "x"}, format="json").status_code, 403)
        self.assertEqual(self.client.post("/api/fees/demo-payment/", {"enrolment": self.kabir_en.pk}, format="json").status_code, 403)

    # --- paying ----------------------------------------------------------------------

    def pay(self, enrolment, amount=None):
        body = {"enrolment": enrolment.pk}
        if amount is not None:
            body["amount"] = str(amount)
        return self.client.post("/api/parent/pay/", body, format="json")

    def test_paying_in_full_clears_dues_issues_a_receipt_and_unblocks_the_exam(self):
        parent, _ = self.login_as_parent()
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.BLOCKED)

        response = self.pay(self.aarav_en)
        self.assertEqual(response.status_code, 201, response.json())
        receipt = response.json()
        self.assertEqual(receipt["amount"], "5000.00")
        self.assertEqual(receipt["balance_after"], "0.00")
        self.assertTrue(receipt["fully_paid"])
        self.assertTrue(receipt["reference"].startswith("SIM-"))
        self.assertTrue(receipt["is_demo"], "the simulated gateway moves no real money")

        self.assertEqual(Payment.objects.filter(fee_demand__enrolment=self.aarav_en).count(), 2)
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.ELIGIBLE)
        self.assertEqual(self.eligibility(self.diya_en).decision, ExamEligibility.Decision.BLOCKED, "the sibling is untouched")
        row = PaymentReceipt.objects.get()
        self.assertEqual((row.paid_by, row.mode), (parent, Payment.Mode.ONLINE))

    def test_partial_payment_goes_to_the_oldest_fee_first_and_stays_blocked(self):
        self.login_as_parent()
        self.assertEqual(self.pay(self.aarav_en, 3500).status_code, 201)
        outstanding = {d.label: d.outstanding for d in FeeDemand.objects.filter(enrolment=self.aarav_en)}
        self.assertEqual(outstanding, {"Tuition": Decimal("0"), "Exam fee": Decimal("1500")})
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.BLOCKED)
        self.assertEqual(self.pay(self.aarav_en, 1500).json()["fully_paid"], True)
        self.assertEqual(PaymentReceipt.objects.filter(enrolment=self.aarav_en).count(), 2)

    def test_cannot_pay_more_than_is_owed_or_when_nothing_is_owed(self):
        self.login_as_parent()
        self.assertEqual(self.pay(self.aarav_en, 5000.01).status_code, 400)
        self.assertEqual(self.pay(self.aarav_en, 0).status_code, 400)
        self.assertEqual(self.pay(self.aarav_en, -5).status_code, 400)
        self.assertFalse(PaymentReceipt.objects.exists())
        self.pay(self.aarav_en)
        self.assertEqual(self.pay(self.aarav_en).status_code, 400, "nothing outstanding any more")
        self.assertEqual(PaymentReceipt.objects.count(), 1, "a double click cannot charge twice")

    def test_parent_cannot_pay_for_another_familys_child(self):
        self.login_as_parent()
        self.assertEqual(self.pay(self.kabir_en).status_code, 404)
        self.assertFalse(PaymentReceipt.objects.exists())
        self.assertEqual(self.eligibility(self.kabir_en).decision, ExamEligibility.Decision.BLOCKED)

    def test_principal_override_survives_a_parent_payment(self):
        d = self.eligibility(self.aarav_en)
        d.overridden_by, d.override_reason = self.principal, "Allowed to sit, parent will pay"
        d.save()
        self.login_as_parent()
        self.pay(self.aarav_en, 1000)
        self.assertTrue(self.eligibility(self.aarav_en).is_overridden)

    # --- the principal's feed -----------------------------------------------------------

    def test_principal_sees_each_parent_payment_as_it_happens(self):
        self.login_as_parent()
        self.pay(self.aarav_en, 1000)
        self.pay(self.diya_en)

        self.client.force_authenticate(self.principal)
        feed = self.client.get("/api/fees/receipts/").json()
        self.assertEqual([r["student"] for r in feed["results"]], ["Diya", "Aarav"], "newest first")
        diya, aarav = feed["results"]
        self.assertTrue(diya["fully_paid"])
        self.assertFalse(aarav["fully_paid"])
        self.assertEqual(aarav["balance_after"], "4000.00")
        self.assertEqual(aarav["section"], "Semester 10 - A")
        self.assertEqual(feed["today"], {"count": 2, "total": "6000.00"})

    def test_feed_can_be_narrowed_to_online_payments(self):
        self.login_as_parent()
        self.pay(self.aarav_en, 500)
        self.client.force_authenticate(self.accountant)
        self.client.post("/api/fees/demo-payment/", {"enrolment": self.kabir_en.pk, "term": self.term.pk}, format="json")
        everything = self.client.get("/api/fees/receipts/").json()["results"]
        online = self.client.get("/api/fees/receipts/?mode=online").json()["results"]
        self.assertEqual(len(everything), 2)
        self.assertEqual([r["student"] for r in online], ["Aarav"])

    def test_only_fee_staff_can_read_the_feed(self):
        for user, expected in ((self.principal, 200), (self.admin, 200), (self.accountant, 200), (self.teacher, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/fees/receipts/").status_code, expected)
        parent, _ = self.login_as_parent()
        self.assertEqual(self.client.get("/api/fees/receipts/").status_code, 403)

    def test_feed_never_shows_another_schools_payments(self):
        other = School.objects.create(name="Beta", code="beta")
        other_year = AcademicYear.objects.create(school=other, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True)
        other_level = ClassLevel.objects.create(school=other, number=5)
        other_section = Section.objects.create(school=other, class_level=other_level, name="A")
        st = Student.objects.create(school=other, admission_number="9", first_name="Stranger")
        en = Enrolment.objects.create(school=other, student=st, academic_year=other_year, section=other_section, roll_number=1)
        PaymentReceipt.objects.create(school=other, enrolment=en, amount=100, mode="cash", balance_after=0)
        self.client.force_authenticate(self.principal)
        self.assertEqual(self.client.get("/api/fees/receipts/").json()["results"], [])

    def test_staff_excel_upload_cannot_claim_an_online_payment(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.ingestion.sheets import build_workbook

        data = build_workbook("s", ["Admission No", "Amount", "Mode"], [["1001", 500, "online"]])
        self.client.force_authenticate(self.accountant)
        response = self.client.post(
            "/api/fees/upload/",
            {"file": SimpleUploadedFile("p.xlsx", data), "term": self.term.pk},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["column"], "Mode")

    def test_existing_staff_payment_paths_now_also_issue_receipts(self):
        self.client.force_authenticate(self.accountant)
        self.client.post("/api/fees/demo-payment/", {"enrolment": self.kabir_en.pk, "term": self.term.pk}, format="json")
        receipt = PaymentReceipt.objects.get()
        self.assertEqual((receipt.enrolment, receipt.amount, receipt.is_demo), (self.kabir_en, Decimal("5000"), True))
