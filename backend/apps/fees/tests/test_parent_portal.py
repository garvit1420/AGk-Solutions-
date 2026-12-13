"""The student fee portal and the principal's payment feed."""

from django.test import override_settings

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.academics.models import ExamScheme, GradeScale, Term
from apps.accounts.constants import Role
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


# Fees and attendance are switched off for the college model; these test the legacy features.
@override_settings(FEATURE_FEES=True, FEATURE_ATTENDANCE=True)
class PortalFixtures(APITestCase):
    """A school with students, fees and a student sign-in helper. No tests of its own."""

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
        cls.teacher = mk(Role.TEACHER, "teacher")

    def setUp(self):
        cache.clear()  # resets the upload/payment throttles between tests

    # --- helpers -----------------------------------------------------------

    def login_as_student(self, student=None):
        """Signs in as one student (Aarav unless told otherwise)."""
        student = student or self.aarav
        user = User.objects.filter(username=f"alpha.{student.first_name.lower()}").first()
        if user is None:
            user = User.objects.create_staff_user(
                school=self.school, role=Role.STUDENT, short_username=student.first_name, password=PASSWORD
            )
            GuardianLink.objects.create(school=self.school, user=user, student=student)
        self.client.force_authenticate(user)
        return user

    def eligibility(self, enrolment):
        return ExamEligibility.objects.get(enrolment=enrolment, term=self.term)


class FeePortalTests(PortalFixtures):
    def test_portal_is_closed_while_a_temporary_password_is_unchanged(self):
        user = self.login_as_student()
        user.must_change_password = True
        user.save(update_fields=["must_change_password"])
        self.assertEqual(self.client.get("/api/parent/children/").status_code, 403)

    # --- what a student sees ---------------------------------------------------

    def test_student_sees_only_their_own_dues(self):
        self.login_as_student()
        body = self.client.get("/api/parent/children/").json()
        self.assertEqual([c["name"] for c in body["children"]], ["Aarav"])
        aarav = body["children"][0]
        self.assertEqual((aarav["due"], aarav["paid"], aarav["outstanding"]), ("5000.00", "0.00", "5000.00"))
        self.assertEqual([d["label"] for d in aarav["demands"]], ["Tuition", "Exam fee"])
        self.assertEqual(aarav["eligibility"][0]["decision"], "blocked")
        self.assertTrue(body["gateway"]["simulated"])

    def test_staff_cannot_use_the_student_portal(self):
        for user in (self.principal, self.teacher):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/parent/children/").status_code, 403)
            self.assertEqual(self.client.post("/api/parent/pay/", {"enrolment": self.aarav_en.pk}, format="json").status_code, 403)

    def test_student_cannot_read_any_staff_endpoint(self):
        self.login_as_student()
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
        user = self.login_as_student()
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
        self.assertEqual(self.eligibility(self.diya_en).decision, ExamEligibility.Decision.BLOCKED, "another student is untouched")
        row = PaymentReceipt.objects.get()
        self.assertEqual((row.paid_by, row.mode), (user, Payment.Mode.ONLINE))

    def test_partial_payment_goes_to_the_oldest_fee_first_and_stays_blocked(self):
        self.login_as_student()
        self.assertEqual(self.pay(self.aarav_en, 3500).status_code, 201)
        outstanding = {d.label: d.outstanding for d in FeeDemand.objects.filter(enrolment=self.aarav_en)}
        self.assertEqual(outstanding, {"Tuition": Decimal("0"), "Exam fee": Decimal("1500")})
        self.assertEqual(self.eligibility(self.aarav_en).decision, ExamEligibility.Decision.BLOCKED)
        self.assertEqual(self.pay(self.aarav_en, 1500).json()["fully_paid"], True)
        self.assertEqual(PaymentReceipt.objects.filter(enrolment=self.aarav_en).count(), 2)

    def test_cannot_pay_more_than_is_owed_or_when_nothing_is_owed(self):
        self.login_as_student()
        self.assertEqual(self.pay(self.aarav_en, 5000.01).status_code, 400)
        self.assertEqual(self.pay(self.aarav_en, 0).status_code, 400)
        self.assertEqual(self.pay(self.aarav_en, -5).status_code, 400)
        self.assertFalse(PaymentReceipt.objects.exists())
        self.pay(self.aarav_en)
        self.assertEqual(self.pay(self.aarav_en).status_code, 400, "nothing outstanding any more")
        self.assertEqual(PaymentReceipt.objects.count(), 1, "a double click cannot charge twice")

    def test_student_cannot_pay_another_students_fees(self):
        self.login_as_student()
        self.assertEqual(self.pay(self.kabir_en).status_code, 404)
        self.assertFalse(PaymentReceipt.objects.exists())
        self.assertEqual(self.eligibility(self.kabir_en).decision, ExamEligibility.Decision.BLOCKED)

    def test_principal_override_survives_a_student_payment(self):
        d = self.eligibility(self.aarav_en)
        d.overridden_by, d.override_reason = self.principal, "Allowed to sit, parent will pay"
        d.save()
        self.login_as_student()
        self.pay(self.aarav_en, 1000)
        self.assertTrue(self.eligibility(self.aarav_en).is_overridden)

    # --- the principal's feed -----------------------------------------------------------

    def test_principal_sees_each_payment_as_it_happens(self):
        self.login_as_student()
        self.pay(self.aarav_en, 1000)
        self.login_as_student(self.diya)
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
        self.login_as_student()
        self.pay(self.aarav_en, 500)
        self.client.force_authenticate(self.principal)
        self.client.post("/api/fees/demo-payment/", {"enrolment": self.kabir_en.pk, "term": self.term.pk}, format="json")
        everything = self.client.get("/api/fees/receipts/").json()["results"]
        online = self.client.get("/api/fees/receipts/?mode=online").json()["results"]
        self.assertEqual(len(everything), 2)
        self.assertEqual([r["student"] for r in online], ["Aarav"])

    def test_only_fee_staff_can_read_the_feed(self):
        for user, expected in ((self.principal, 200), (self.teacher, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/fees/receipts/").status_code, expected)
        self.login_as_student()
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
        self.client.force_authenticate(self.principal)
        response = self.client.post(
            "/api/fees/upload/",
            {"file": SimpleUploadedFile("p.xlsx", data), "term": self.term.pk},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["errors"][0]["column"], "Mode")

    def test_existing_staff_payment_paths_now_also_issue_receipts(self):
        self.client.force_authenticate(self.principal)
        self.client.post("/api/fees/demo-payment/", {"enrolment": self.kabir_en.pk, "term": self.term.pk}, format="json")
        receipt = PaymentReceipt.objects.get()
        self.assertEqual((receipt.enrolment, receipt.amount, receipt.is_demo), (self.kabir_en, Decimal("5000"), True))
