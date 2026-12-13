"""The settings registry: defaults, overrides, validation and the superuser API."""

import io
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.academics.models import Term
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.core.models import SchoolSetting
from apps.core.settings_registry import (
    REGISTRY,
    InvalidSetting,
    default_for,
    get_setting,
    validate,
)
from apps.schools.models import School
from apps.validation.engine import run_validation
from apps.validation.models import Discrepancy

MEDIA = Path(tempfile.mkdtemp(prefix="agk-settings-media-"))


@override_settings(MEDIA_ROOT=MEDIA, PRIVATE_MEDIA_ROOT=MEDIA / "private")
class SettingsRegistryTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", per_section=15, seed=7, stdout=io.StringIO())
        cls.school = School.objects.get(code="sunrise")
        # The demo turns fees on; these tests are about the defaults.
        SchoolSetting.objects.filter(school=cls.school, key="feature.fees").delete()
        cls.term = Term.objects.get(school=cls.school, exam_scheme__academic_year__is_current=True)
        cls.superuser = User.objects.create_superuser(username="root", password="x-12345678ab")
        cls.principal = User.objects.get(username="sunrise.principal")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_defaults_equal_the_old_constants(self):
        self.assertEqual(default_for("result.passing_percentage"), 33)
        self.assertEqual(default_for("rules.r13.min_subjects"), 3)
        self.assertEqual(default_for("rules.r13.high_avg"), 75)
        self.assertEqual(default_for("rules.r13.low_score"), 25)
        self.assertEqual(default_for("rules.r14.min_students"), 10)
        self.assertEqual(default_for("rules.enabled"), ["R01", "R02", "R04", "R05", "R12", "R13", "R14", "R15"])
        self.assertFalse(default_for("feature.fees"))
        self.assertFalse(default_for("feature.attendance"))
        for key in REGISTRY:
            self.assertEqual(validate(key, default_for(key)) is None, False, key)

    def test_an_override_changes_rule_output(self):
        run_validation(self.school, self.term)
        self.assertTrue(Discrepancy.objects.filter(rule_code="R13", status="open").exists())
        SchoolSetting.objects.create(school=self.school, key="rules.r13.low_score", value=0)
        run_validation(self.school, self.term)
        self.assertFalse(Discrepancy.objects.filter(rule_code="R13", status="open").exists())
        self.assertEqual(get_setting(self.school, "rules.r13.low_score"), 0)

    def test_disabling_a_rule_stops_it_running(self):
        SchoolSetting.objects.create(school=self.school, key="rules.enabled", value=["R05"])
        run = run_validation(self.school, self.term)
        self.assertEqual(run.rules_executed, 1)
        self.assertEqual(set(Discrepancy.objects.values_list("rule_code", flat=True)), {"R05"})

    def test_invalid_values_are_rejected(self):
        for key, value in [
            ("result.passing_percentage", 101),
            ("result.passing_percentage", "33"),
            ("rules.r14.min_students", 1),
            ("rules.enabled", ["R99"]),
            ("ai.provider", "skynet"),
            ("result.grade_bands", [["A", 50]]),
            ("no.such.key", 1),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(InvalidSetting):
                validate(key, value)

    def test_superuser_can_change_a_setting_and_it_is_audited(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.patch("/api/settings/", {"result.passing_percentage": 40}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(get_setting(self.school, "result.passing_percentage"), 40)
        entry = AuditLog.objects.get(action=AuditLog.Action.SETTING_CHANGED)
        self.assertEqual(entry.before, {"result.passing_percentage": 33})
        self.assertEqual(entry.after, {"result.passing_percentage": 40})
        listed = self.client.get("/api/settings/").json()["settings"]
        self.assertEqual(next(s for s in listed if s["key"] == "result.passing_percentage")["value"], 40)

    def test_invalid_value_is_400_and_nothing_is_saved(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.patch(
            "/api/settings/",
            {"result.passing_percentage": 40, "analysis.daily_cap": -1},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("analysis.daily_cap", response.json())
        self.assertFalse(SchoolSetting.objects.filter(key="result.passing_percentage").exists())

    def test_only_a_superuser_may_use_the_settings_api(self):
        for user in (self.principal, User.objects.get(username="teacher.cse1"),
                     User.objects.get(username="student.cse001")):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/settings/").status_code, 403)
            self.assertEqual(
                self.client.patch("/api/settings/", {"analysis.daily_cap": 9}, format="json").status_code, 403
            )

    def test_the_passing_percentage_setting_changes_results(self):
        from apps.reports.models import TermResult
        from apps.reports.services.compute import compute_results

        compute_results(self.term.pk)
        before = TermResult.objects.filter(outcome="fail").count()
        SchoolSetting.objects.create(school=self.school, key="result.passing_percentage", value=Decimal("70").__int__())
        compute_results(self.term.pk)
        self.assertGreater(TermResult.objects.filter(outcome="fail").count(), before)
