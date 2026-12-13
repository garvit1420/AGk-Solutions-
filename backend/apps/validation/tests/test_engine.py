"""End-to-end tests of the discrepancy engine against the seeded demo college."""

import io
import json
import shutil
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.core.models import SchoolSetting
from apps.academics.models import Term
from apps.accounts.models import User
from apps.exams.services import record_entry
from apps.reports.services import PublishBlocked, compute_results, publish_results
from apps.schools.models import School
from apps.validation.engine import run_validation
from apps.validation.rules import enabled_rules
from apps.core.settings_registry import DEFAULT_RULES, load_settings
from apps.validation.models import Discrepancy

MEDIA = Path(tempfile.mkdtemp(prefix="agk-test-media-"))


@override_settings(MEDIA_ROOT=MEDIA, PRIVATE_MEDIA_ROOT=MEDIA / "private", DEMO_MODE=True)
class EngineAgainstSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", per_section=15, seed=7, stdout=io.StringIO())
        cls.school = School.objects.get(code="sunrise")
        # The demo turns fees on; these tests are about the defaults.
        SchoolSetting.objects.filter(school=cls.school, key="feature.fees").delete()
        cls.term = Term.objects.get(school=cls.school, exam_scheme__academic_year__is_current=True)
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
        self.assertEqual(rules, set(DEFAULT_RULES), "every active rule should have a planted case")
        self.assertEqual(len(rules), 8)
        self.assertEqual(len(self.planted), 27)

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
        d = Discrepancy.objects.filter(school=self.school, rule_code="R04").first()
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

    def test_a_missing_mark_is_information_not_a_blocker(self):
        run_validation(self.school, self.term)
        severities = set(
            Discrepancy.objects.filter(school=self.school, rule_code="R02").values_list(
                "severity", flat=True
            )
        )
        self.assertEqual(severities, {"info"})

    def test_attendance_and_fee_rules_are_off_by_default_and_return_when_switched_on(self):
        off = {r.code for r in enabled_rules(load_settings(self.school))}
        self.assertFalse(off & {"R03", "R07", "R08", "R09", "R10", "R16"})
        with self.settings(FEATURE_ATTENDANCE=True, FEATURE_FEES=True):
            on = {r.code for r in enabled_rules(load_settings(self.school))}
        self.assertEqual(len(on), 14)
