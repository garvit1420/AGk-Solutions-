"""End-to-end tests of the discrepancy engine against the seeded demo school."""

import io
import json
import shutil
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.academics.models import Term
from apps.accounts.models import User
from apps.exams.services import record_entry
from apps.reports.services import PublishBlocked, compute_results, publish_results
from apps.schools.models import School
from apps.validation.engine import run_validation
from apps.validation.models import Discrepancy

MEDIA = Path(tempfile.mkdtemp(prefix="agk-test-media-"))


@override_settings(MEDIA_ROOT=MEDIA)
class EngineAgainstSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", per_section=15, seed=7, stdout=io.StringIO())
        cls.school = School.objects.get(code="sunrise")
        cls.term = Term.objects.get(school=cls.school, name="Term 1")
        cls.principal = User.objects.get(username="sunrise.principal")
        manifest = MEDIA / "demo" / f"planted-sunrise-term{cls.term.pk}.json"
        cls.planted = {p["fingerprint"]: p for p in json.loads(manifest.read_text())}

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def found(self):
        return set(
            Discrepancy.objects.filter(school=self.school, term=self.term).values_list(
                "fingerprint", flat=True
            )
        )

    def test_every_planted_error_is_found_and_nothing_else(self):
        run_validation(self.school, self.term)
        found = self.found()
        self.assertEqual(set(self.planted) - found, set(), "planted errors the engine missed")
        self.assertEqual(found - set(self.planted), set(), "findings that were not planted")
        rules = {p["rule"] for p in self.planted.values()}
        self.assertGreaterEqual(len(rules), 14, "every rule should have at least one planted case")

    def test_rerunning_does_not_duplicate_findings(self):
        run_validation(self.school, self.term)
        first = Discrepancy.objects.filter(school=self.school).count()
        run_validation(self.school, self.term)
        self.assertEqual(Discrepancy.objects.filter(school=self.school).count(), first)

    def test_fixing_the_data_auto_resolves_the_finding(self):
        run_validation(self.school, self.term)
        d = Discrepancy.objects.filter(school=self.school, rule_code="R05").first()
        record_entry(d.exam, d.enrolment, "present", "12", self.principal)
        run_validation(self.school, self.term)
        d.refresh_from_db()
        self.assertEqual(d.status, Discrepancy.Status.RESOLVED)
        self.assertIsNone(d.resolved_by)

    def test_dismissed_finding_stays_dismissed_on_rerun(self):
        run_validation(self.school, self.term)
        d = Discrepancy.objects.filter(school=self.school, rule_code="R12").first()
        Discrepancy.objects.filter(pk=d.pk).update(
            status=Discrepancy.Status.DISMISSED, resolution_note="Genuine zero; copy was blank."
        )
        run_validation(self.school, self.term)
        d.refresh_from_db()
        self.assertEqual(d.status, Discrepancy.Status.DISMISSED)

    def test_wrongly_closed_finding_reopens_on_rerun(self):
        run_validation(self.school, self.term)
        d = Discrepancy.objects.filter(school=self.school, rule_code="R07").first()
        Discrepancy.objects.filter(pk=d.pk).update(
            status=Discrepancy.Status.RESOLVED, resolution_note="Marked fixed without fixing."
        )
        run_validation(self.school, self.term)
        d.refresh_from_db()
        self.assertEqual(d.status, Discrepancy.Status.OPEN)

    def test_publishing_is_refused_while_blockers_are_open(self):
        run_validation(self.school, self.term)
        compute_results(self.school, self.term)
        with self.assertRaises(PublishBlocked):
            publish_results(self.school, self.term, self.principal)

    def test_ineligible_students_results_are_withheld(self):
        compute_results(self.school, self.term)
        from apps.fees.models import ExamEligibility
        from apps.reports.models import TermResult

        blocked = ExamEligibility.objects.filter(
            school=self.school, term=self.term, decision="blocked", overridden_by__isnull=True
        ).values_list("enrolment_id", flat=True)
        statuses = set(
            TermResult.objects.filter(enrolment_id__in=blocked).values_list("status", flat=True)
        )
        self.assertEqual(statuses, {TermResult.Status.WITHHELD})
