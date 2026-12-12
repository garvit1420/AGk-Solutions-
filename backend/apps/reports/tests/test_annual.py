"""Annual result: the promotion rule and the publishing gate."""

from datetime import date
from decimal import Decimal

from django.test import TestCase, override_settings

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    Term,
)
from apps.accounts.constants import Role
from apps.accounts.models import User
from apps.exams.models import Exam, MarkEntry
from apps.reports.models import AnnualResult, TermResult
from apps.reports.services import (
    PublishBlocked,
    compute_annual_results,
    promotion_for,
    publish_annual_results,
)
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

Promotion = AnnualResult.Promotion


class PromotionRuleTests(TestCase):
    def setUp(self):
        self.school = School(no_detention_up_to_class=8, compartment_max_subjects=2)

    def test_young_students_are_promoted_even_with_failures(self):
        promotion, note = promotion_for(self.school, 6, ["Hindi", "Maths", "EVS"], False)
        self.assertEqual(promotion, Promotion.PROMOTED)
        self.assertIn("Remedial support needed in: Hindi, Maths, EVS", note)

    def test_senior_with_no_failures_is_promoted(self):
        self.assertEqual(promotion_for(self.school, 9, [], False)[0], Promotion.PROMOTED)

    def test_senior_with_one_or_two_failures_gets_compartment(self):
        for failed in (["Maths"], ["Maths", "Science"]):
            with self.subTest(failed=failed):
                promotion, note = promotion_for(self.school, 10, failed, False)
                self.assertEqual(promotion, Promotion.COMPARTMENT)
                self.assertIn("Supplementary exam in", note)

    def test_senior_with_three_failures_is_detained(self):
        self.assertEqual(
            promotion_for(self.school, 9, ["A", "B", "C"], False)[0], Promotion.DETAINED
        )

    def test_incomplete_overrides_everything(self):
        self.assertEqual(promotion_for(self.school, 3, [], True)[0], Promotion.INCOMPLETE)

    def test_limits_are_per_school_settings(self):
        strict = School(no_detention_up_to_class=0, compartment_max_subjects=1)
        self.assertEqual(promotion_for(strict, 5, ["A", "B"], False)[0], Promotion.DETAINED)


class AnnualComputationTests(TestCase):
    """Two terms at 50% each, one subject, one Class 9 student."""

    def setUp(self):
        s = self.school = School.objects.create(name="T", code="t")
        year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31), is_current=True
        )
        level = ClassLevel.objects.create(school=s, number=9)
        section = Section.objects.create(school=s, class_level=level, name="A")
        scale = GradeScale.objects.create(school=s, name="G")
        GradeBand.objects.create(school=s, grade_scale=scale, grade="P", min_percent=33, max_percent=100)
        GradeBand.objects.create(school=s, grade_scale=scale, grade="E", min_percent=0, max_percent=32.99)
        self.scheme = ExamScheme.objects.create(
            school=s, name="S", academic_year=year, grade_scale=scale, passing_percent=33
        )
        self.scheme.class_levels.set([level])
        self.subject = Subject.objects.create(school=s, class_level=level, name="Maths", code="M")
        student = Student.objects.create(school=s, admission_number="1", first_name="A")
        self.enrolment = Enrolment.objects.create(
            school=s, student=student, academic_year=year, section=section, roll_number=1
        )
        self.terms = []
        for seq, start in ((1, date(2026, 9, 1)), (2, date(2027, 3, 1))):
            term = Term.objects.create(
                school=s, exam_scheme=self.scheme, name=f"Term {seq}", sequence=seq, weight_percent=50, starts_on=start
            )
            component = AssessmentComponent.objects.create(
                school=s, term=term, name="Exam", code=f"E{seq}", max_marks=100
            )
            exam = Exam.objects.create(
                school=s, academic_year=year, component=component, section=section, subject=self.subject
            )
            self.terms.append((term, exam))
        self.principal = User.objects.create_user(
            username="t.p", password="x-12345678ab", school=s, role=Role.PRINCIPAL
        )

    def set_marks(self, *values):
        for (_, exam), value in zip(self.terms, values):
            MarkEntry.objects.update_or_create(
                school=self.school, exam=exam, enrolment=self.enrolment,
                defaults={"marks_obtained": Decimal(value), "is_absent": False},
            )

    def test_annual_percent_is_the_weighted_average_of_terms(self):
        self.set_marks(20, 60)  # 20% and 60% -> 40% annual: passes overall
        compute_annual_results(self.school, self.scheme)
        result = AnnualResult.objects.get(enrolment=self.enrolment)
        self.assertEqual(result.percent, Decimal("40.00"))
        self.assertEqual(result.promotion, Promotion.PROMOTED)
        row = result.subject_results.get()
        self.assertEqual(row.term_percents, {str(self.terms[0][0].id): "20.00", str(self.terms[1][0].id): "60.00"})

    def test_failing_the_annual_percent_means_compartment_for_class_nine(self):
        self.set_marks(20, 30)  # 25% annual
        compute_annual_results(self.school, self.scheme)
        result = AnnualResult.objects.get(enrolment=self.enrolment)
        self.assertEqual(result.promotion, Promotion.COMPARTMENT)
        self.assertEqual(result.subjects_failed, 1)

    def test_missing_term_marks_make_the_result_incomplete(self):
        self.set_marks(70)  # Term 2 not uploaded
        compute_annual_results(self.school, self.scheme)
        self.assertEqual(
            AnnualResult.objects.get(enrolment=self.enrolment).promotion, Promotion.INCOMPLETE
        )

    def test_publishing_requires_every_term_published(self):
        self.set_marks(70, 80)
        compute_annual_results(self.school, self.scheme)
        with self.assertRaisesMessage(PublishBlocked, "Term 1, Term 2"):
            publish_annual_results(self.school, self.scheme, self.principal)

        TermResult.objects.filter(school=self.school).update(status=TermResult.Status.PUBLISHED)
        self.assertEqual(publish_annual_results(self.school, self.scheme, self.principal), 1)
        self.assertEqual(
            AnnualResult.objects.get(enrolment=self.enrolment).status, AnnualResult.Status.PUBLISHED
        )

    def test_published_annual_results_are_never_recomputed(self):
        self.set_marks(70, 80)
        compute_annual_results(self.school, self.scheme)
        TermResult.objects.filter(school=self.school).update(status=TermResult.Status.PUBLISHED)
        publish_annual_results(self.school, self.scheme, self.principal)
        before = AnnualResult.objects.get(enrolment=self.enrolment)

        MarkEntry.objects.filter(school=self.school).update(marks_obtained=Decimal("10"))
        compute_annual_results(self.school, self.scheme)
        after = AnnualResult.objects.get(enrolment=self.enrolment)
        self.assertEqual((after.pk, after.percent), (before.pk, before.percent))

    @override_settings(FEATURE_FEES=True)
    def test_student_barred_for_fees_is_incomplete_not_failed(self):
        from apps.fees.models import ExamEligibility

        term2 = self.terms[1][0]
        ExamEligibility.objects.create(
            school=self.school,
            academic_year=self.scheme.academic_year,
            enrolment=self.enrolment,
            term=term2,
            decision=ExamEligibility.Decision.BLOCKED,
            outstanding_amount=Decimal("5000"),
            reason="Rs. 5000 fees outstanding",
        )
        # Barred from Term 2, so the sheet records them as not eligible (absent).
        self.set_marks(70)
        MarkEntry.objects.create(
            school=self.school, exam=self.terms[1][1], enrolment=self.enrolment,
            marks_obtained=None, is_absent=True,
        )
        compute_annual_results(self.school, self.scheme)

        term_result = TermResult.objects.get(enrolment=self.enrolment, term=term2)
        self.assertEqual(term_result.outcome, TermResult.Outcome.INCOMPLETE)
        annual = AnnualResult.objects.get(enrolment=self.enrolment)
        self.assertEqual(annual.promotion, Promotion.INCOMPLETE)
        self.assertIn("Term 2", annual.promotion_note)
