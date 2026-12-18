"""What a student can and cannot see of their results in the portal."""

from django.test import override_settings

from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APITestCase

from apps.academics.models import ExamScheme, GradeScale, Subject, Term
from apps.accounts.constants import Role
from apps.reports.models import AnnualResult, AnnualSubjectResult, SubjectResult, TermResult
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, GuardianLink, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"


# Fees and attendance are switched off for the college model; these test the legacy features.
@override_settings(FEATURE_FEES=True, FEATURE_ATTENDANCE=True)
class ParentResultsTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        level = ClassLevel.objects.create(school=s, number=7)
        section = Section.objects.create(school=s, class_level=level, name="A")
        scale = GradeScale.objects.create(school=s, name="G")
        cls.scheme = scheme = ExamScheme.objects.create(school=s, name="S", academic_year=year, grade_scale=scale)
        scheme.class_levels.add(level)
        cls.t1 = Term.objects.create(school=s, exam_scheme=scheme, name="Term 1", sequence=1, weight_percent=50)
        cls.t2 = Term.objects.create(school=s, exam_scheme=scheme, name="Term 2", sequence=2, weight_percent=50)
        cls.maths = Subject.objects.create(school=s, class_level=level, name="Maths", code="MATH")

        def child(adm, name, phone):
            st = Student.objects.create(school=s, admission_number=adm, first_name=name, guardian_phone=phone)
            en = Enrolment.objects.create(school=s, student=st, academic_year=year, section=section, roll_number=int(adm))
            return st, en

        cls.aarav, cls.aarav_en = child("1", "Aarav", "9876543210")
        cls.kabir, cls.kabir_en = child("2", "Kabir", "9123456780")

        cls.parent = User.objects.create_staff_user(school=s, role=Role.STUDENT, short_username="p1", password=PASSWORD)
        cls.stranger = User.objects.create_staff_user(school=s, role=Role.STUDENT, short_username="p2", password=PASSWORD)
        GuardianLink.objects.create(school=s, user=cls.parent, student=cls.aarav)
        GuardianLink.objects.create(school=s, user=cls.stranger, student=cls.kabir)

        def term_result(enrolment, term, status, percent, reason=""):
            r = TermResult.objects.create(
                school=s, academic_year=year, enrolment=enrolment, term=term, total_obtained=percent,
                total_max=100, percent=percent, grade="A2", outcome="pass", status=status, withheld_reason=reason,
            )
            SubjectResult.objects.create(
                school=s, term_result=r, subject=cls.maths, marks_obtained=percent, marks_max=100,
                percent=percent, grade="A2", is_pass=True,
            )
            return r

        cls.published = term_result(cls.aarav_en, cls.t1, TermResult.Status.PUBLISHED, 85)
        cls.draft = term_result(cls.aarav_en, cls.t2, TermResult.Status.DRAFT, 40)
        cls.kabir_published = term_result(cls.kabir_en, cls.t1, TermResult.Status.PUBLISHED, 70)

        cls.annual = AnnualResult.objects.create(
            school=s, academic_year=year, exam_scheme=scheme, enrolment=cls.aarav_en, percent=80,
            grade="A2", promotion="promoted", status=AnnualResult.Status.PUBLISHED,
        )
        AnnualSubjectResult.objects.create(school=s, annual_result=cls.annual, subject=cls.maths, percent=80, grade="A2")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.parent)

    def children(self):
        return self.client.get("/api/parent/children/").json()["children"]

    def test_published_results_are_listed_and_drafts_are_invisible(self):
        results = self.children()[0]["results"]
        self.assertEqual([(r["kind"], r["title"]) for r in results], [("term", "Term 1"), ("annual", "Annual result")])
        term = results[0]
        self.assertEqual((term["percent"], term["grade"], term["outcome_label"], term["held"]), ("85.00", "A2", "Pass", False))
        self.assertNotIn(self.draft.pk, [r["id"] for r in results if r["kind"] == "term"])

    def test_withheld_result_is_listed_with_its_reason_but_no_marks(self):
        TermResult.objects.filter(pk=self.published.pk).update(
            status=TermResult.Status.WITHHELD, withheld_reason="Rs. 5000 fees outstanding"
        )
        term = self.children()[0]["results"][0]
        self.assertTrue(term["held"])
        self.assertIn("5000", term["note"])
        self.assertEqual((term["percent"], term["grade"], term["outcome"]), (None, None, None))

    def test_parent_opens_the_published_marksheet(self):
        response = self.client.get(f"/api/parent/report-card/term/{self.published.pk}/")
        self.assertEqual(response.status_code, 200, response.content)
        card = response.json()
        self.assertEqual(card["student"]["name"], "Aarav")
        self.assertEqual(card["subjects"][0]["subject"], "Maths")
        self.assertEqual(card["percent"], "85.00")

    def test_parent_opens_the_published_annual_card(self):
        response = self.client.get(f"/api/parent/report-card/annual/{self.annual.pk}/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["promotion"], "promoted")

    def test_a_draft_does_not_exist_as_far_as_a_parent_can_tell(self):
        self.assertEqual(self.client.get(f"/api/parent/report-card/term/{self.draft.pk}/").status_code, 404)

    def test_a_withheld_card_explains_why_and_shows_no_marks(self):
        TermResult.objects.filter(pk=self.published.pk).update(
            status=TermResult.Status.WITHHELD, withheld_reason="Rs. 5000 fees outstanding"
        )
        response = self.client.get(f"/api/parent/report-card/term/{self.published.pk}/")
        self.assertEqual(response.status_code, 403)
        self.assertIn("5000", response.json()["detail"])
        self.assertNotIn("subjects", response.json())

    def test_a_parent_cannot_open_another_familys_marksheet(self):
        self.assertEqual(self.client.get(f"/api/parent/report-card/term/{self.kabir_published.pk}/").status_code, 404)
        self.client.force_authenticate(self.stranger)
        self.assertEqual(self.client.get(f"/api/parent/report-card/term/{self.published.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/parent/report-card/annual/{self.annual.pk}/").status_code, 404)

    def test_a_parent_cannot_use_the_staff_report_card_endpoints(self):
        self.assertEqual(self.client.get(f"/api/results/{self.published.pk}/report-card/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/results/annual/{self.annual.pk}/report-card/").status_code, 403)

    def test_staff_cannot_use_the_parent_endpoint(self):
        teacher = User.objects.create_staff_user(school=self.school, role=Role.TEACHER, short_username="ct", password=PASSWORD)
        self.client.force_authenticate(teacher)
        self.assertEqual(self.client.get(f"/api/parent/report-card/term/{self.published.pk}/").status_code, 403)

    def test_staff_report_cards_still_work_after_the_refactor(self):
        principal = User.objects.create_staff_user(school=self.school, role=Role.PRINCIPAL, short_username="pr", password=PASSWORD)
        self.client.force_authenticate(principal)
        self.assertEqual(self.client.get(f"/api/results/{self.published.pk}/report-card/").status_code, 200)
        self.assertEqual(self.client.get(f"/api/results/annual/{self.annual.pk}/report-card/").status_code, 200)
        # Staff still see drafts, which a parent never does.
        self.assertEqual(self.client.get(f"/api/results/{self.draft.pk}/report-card/").status_code, 200)

    def test_parent_must_change_a_temporary_password_before_seeing_results(self):
        User.objects.filter(pk=self.parent.pk).update(must_change_password=True)
        self.client.force_authenticate(User.objects.get(pk=self.parent.pk))
        self.assertEqual(self.client.get(f"/api/parent/report-card/term/{self.published.pk}/").status_code, 403)
