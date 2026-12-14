"""Teachers stay inside their own classes, and publishing re-checks the marks."""

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.constants import Role
from apps.reports.services import PublishBlocked, compute_results, publish_results
from apps.validation.models import Discrepancy, Severity, ValidationRun

from .college import build_college, enter, make_user


class ScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        cls.principal = make_user(cls.school, "tc.principal", Role.PRINCIPAL)
        cls.stranger = make_user(cls.school, "tc.stranger", Role.TEACHER)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def test_teachers_cannot_use_the_office_paper_screens(self):
        for user in (self.stranger, self.teacher):
            client = self.client_for(user)
            for url in (f"/api/exams/{self.ds_mid.pk}/sheet/", f"/api/exams/{self.ds_mid.pk}/template/"):
                self.assertEqual(client.get(url).status_code, 403, (user.username, url))

    def test_principal_dashboard_loads(self):
        response = self.client_for(self.principal).get("/api/dashboard/", {"term": self.term.pk})
        self.assertEqual(response.status_code, 200)

    def test_only_the_principal_can_close_a_finding(self):
        run = ValidationRun.objects.create(school=self.school, academic_year=self.year, term=self.term)
        finding = Discrepancy.objects.create(
            validation_run=run,
            school=self.school, term=self.term, section=self.cse_a, rule_code="R12",
            severity=Severity.WARNING, message="Zero marks", fingerprint="scope-test",
        )
        body = {"action": "acknowledge", "note": "Seen and fine"}
        url = f"/api/discrepancies/{finding.pk}/close/"
        response = self.client_for(self.teacher).post(url, body, format="json")
        self.assertEqual(response.status_code, 403)
        finding.refresh_from_db()
        self.assertEqual(finding.status, Discrepancy.Status.OPEN)
        self.assertEqual(self.client_for(self.principal).post(url, body, format="json").status_code, 200)

    def test_publishing_rechecks_marks_changed_since_the_last_run(self):
        for paper in (self.ds_mid, self.ds_end, self.dl_mid, self.dl_end):
            enter(self.teacher, paper, self.students, [10, 11, 12, 13, 14])
        for paper in (self.nt_mid, self.nt_end):
            enter(self.ece_teacher, paper, self.ece_students, [10, 11])
        compute_results(self.school, self.term)
        # Goes over the maximum without anyone running the check again.
        self.ds_mid.mark_entries.filter(enrolment__student=self.students[0]).update(marks_obtained=99)
        with self.assertRaises(PublishBlocked):
            publish_results(self.school, self.term, self.principal)
