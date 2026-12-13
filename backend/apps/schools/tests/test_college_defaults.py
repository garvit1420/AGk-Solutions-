"""What a new college gets before anyone changes its rules."""

from django.test import TestCase

from apps.fees.models import ExamEligibility
from apps.fees.services import decide
from apps.schools.models import School


class NewCollegeDefaultsTests(TestCase):
    def test_no_automatic_promotion_and_dues_block_from_the_first_semester(self):
        college = School.objects.create(name="New College", code="new")
        self.assertEqual((college.no_detention_up_to_class, college.fee_gate_from_class), (0, 1))
        decision, _ = decide(college, 1, 500)
        self.assertEqual(decision, ExamEligibility.Decision.BLOCKED)
