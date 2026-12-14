"""Result computation, feedback and student statistics on a hand-computed dataset.

CSE totals out of 200 give percentages [50, 60, 60, 70, 80]:
mean 64, population variance (196+16+16+36+256)/5 = 104, standard deviation 10.20.
"""

from django.db.models import F, Window
from django.db.models.functions import Rank
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from apps.accounts.constants import Role
from apps.core.models import SchoolSetting
from apps.exams.tests.college import build_college, enter, make_user
from apps.reports.models import TermResult
from apps.reports.services import stats
from apps.reports.services.compute import compute_results

SCORES = [50, 60, 60, 70, 80]


class StatisticsFunctionTests(SimpleTestCase):
    def test_mean_variance_and_standard_deviation_are_population_figures(self):
        self.assertEqual(stats.mean(SCORES), 64)
        self.assertEqual(stats.variance(SCORES), 104)
        self.assertAlmostEqual(stats.std_dev(SCORES), 10.198039, places=5)

    def test_ranks_share_on_ties(self):
        self.assertEqual([stats.competition_rank(x, SCORES) for x in SCORES], [5, 3, 3, 2, 1])

    def test_percentile_counts_half_of_the_ties(self):
        self.assertEqual([stats.percentile(x, SCORES) for x in SCORES], [10, 40, 40, 70, 90])

    def test_z_score_is_zero_when_everyone_is_equal(self):
        equal = [55, 55, 55]
        self.assertEqual(stats.z_score(55, stats.mean(equal), stats.std_dev(equal)), 0)

    def test_distribution_marks_your_bin_and_puts_100_in_the_last(self):
        result = stats.distribution([5, 50, 59.99, 100], 100)
        self.assertEqual(result["counts"], [1, 0, 0, 0, 0, 2, 0, 0, 0, 1])
        self.assertEqual(result["you_bin"], 9)


class CollegeData:
    @classmethod
    def setUpTestData(cls):
        build_college(cls)
        # Asha is 60% in DS and 40% in DL (50% overall); everyone else scores
        # the same percentage in both, so overall is [50, 60, 60, 70, 80].
        for paper, values in (
            (cls.ds_mid, [18, 18, 18, 21, 24]),
            (cls.ds_end, [42, 42, 42, 49, 56]),
            (cls.dl_mid, [12, 18, 18, 21, 24]),
            (cls.dl_end, [28, 42, 42, 49, 56]),
        ):
            enter(cls.teacher, paper, cls.students, values)
        enter(cls.ece_teacher, cls.nt_mid, cls.ece_students, [27, 12])
        enter(cls.ece_teacher, cls.nt_end, cls.ece_students, [63, 28])

    def result_of(self, student):
        return TermResult.objects.get(enrolment__student=student)


class ComputeTests(CollegeData, APITestCase):
    def setUp(self):
        compute_results(self.term.pk)

    def test_one_semester_can_be_published_on_its_own(self):
        self.client.force_authenticate(make_user(self.school, "tc.principal", Role.PRINCIPAL))
        number = self.cse_a.class_level.number
        url = "/api/results/publish/"

        other = self.client.post(url, {"term": self.term.pk, "semester": number + 1})
        self.assertEqual(other.status_code, 409, other.content)
        self.assertFalse(TermResult.objects.filter(status=TermResult.Status.PUBLISHED).exists())

        listed = self.client.get(f"/api/results/?term={self.term.pk}&semester={number + 1}").json()
        self.assertEqual((listed["results"], listed["counts"]), ([], {}))

        mine = self.client.post(url, {"term": self.term.pk, "semester": number})
        self.assertEqual(mine.status_code, 200, mine.content)
        self.assertEqual(
            TermResult.objects.filter(status=TermResult.Status.PUBLISHED).count(), mine.json()["published"]
        )

    def test_remaking_grade_cards_counts_only_the_branchs_subjects(self):
        self.client.force_authenticate(make_user(self.school, "tc.principal", Role.PRINCIPAL))
        before = self.result_of(self.students[0])

        response = self.client.post("/api/class/compute/", {"term": self.term.pk, "section": self.cse_a.pk})

        self.assertEqual(response.status_code, 200, response.content)
        after = self.result_of(self.students[0])
        self.assertEqual(
            (after.total_obtained, after.total_max, after.dept_rank, after.college_rank),
            (before.total_obtained, before.total_max, before.dept_rank, before.college_rank),
        )

    def test_one_section_is_published_without_waiting_for_the_others(self):
        TermResult.objects.filter(enrolment__section=self.ece_a).update(outcome=TermResult.Outcome.INCOMPLETE)
        self.client.force_authenticate(make_user(self.school, "tc.principal", Role.PRINCIPAL))

        response = self.client.post("/api/results/publish/", {"term": self.term.pk, "section": self.cse_a.pk})

        self.assertEqual(response.status_code, 200, response.content)
        published = TermResult.objects.filter(status=TermResult.Status.PUBLISHED)
        self.assertEqual(set(published.values_list("enrolment__section", flat=True)), {self.cse_a.pk})
        self.ds_mid.refresh_from_db()
        self.nt_mid.refresh_from_db()
        self.assertEqual((self.ds_mid.status == "published", self.nt_mid.status == "published"), (True, False))

    def test_totals_percentages_ranks_and_cohort_figures(self):
        expected = [
            # percent, total, dept_rank, college_rank, percentile, z
            (50, 100, 5, 6, 10, "-1.37"),
            (60, 120, 3, 4, 40, "-0.39"),
            (60, 120, 3, 4, 40, "-0.39"),
            (70, 140, 2, 3, 70, "0.59"),
            (80, 160, 1, 2, 90, "1.57"),
        ]
        for student, (percent, total, dept_rank, college_rank, percentile, z) in zip(self.students, expected):
            r = self.result_of(student)
            self.assertEqual(
                (r.percent, r.total_obtained, r.total_max, r.dept_rank, r.dept_size,
                 r.college_rank, r.college_size, r.percentile, str(r.z_score)),
                (percent, total, 200, dept_rank, 5, college_rank, 7, percentile, z),
                student.first_name,
            )
            self.assertEqual((str(r.mean), str(r.variance), str(r.std_dev)), ("64.00", "104.00", "10.20"))
            # College topper is the ECE student with 90 out of 100.
            self.assertEqual((r.topper_marks, r.topper_percentage), (90, 90))

    def test_stored_ranks_match_the_database_rank_function(self):
        ranked = TermResult.objects.filter(term=self.term).annotate(
            db_rank=Window(Rank(), order_by=F("percent").desc())
        )
        for r in ranked:
            self.assertEqual(r.college_rank, r.db_rank)

    def test_missing_papers_are_excluded_and_counted(self):
        from apps.exams.models import MarkEntry

        MarkEntry.objects.filter(exam=self.dl_end, enrolment__student=self.students[1]).delete()
        compute_results(self.term.pk)
        r = self.result_of(self.students[1])
        self.assertEqual((r.total_obtained, r.total_max, r.missing_papers), (78, 130, 1))
        self.assertIn("1 paper(s) have no mark yet", r.feedback)

    def test_feedback_holds_the_numbers_and_subject_names(self):
        text = self.result_of(self.students[0]).feedback
        for part in (
            "100 out of 200", "50%", "Department rank 5 / 5", "college rank 6 / 7",
            "percentile in department 10.0", "mean 64%", "standard deviation 10.2", "variance 104",
            "below the department average by 1.37 standard deviations",
            "topper scored 160 out of 200 marks",
            "Strongest subject: Data Structures (60%)", "Weakest subject: Digital Logic (40%)",
            "Digital Logic (End Term, Midterm)",
        ):
            self.assertIn(part, text)
        self.assertLessEqual(len(text), 1500)

    def test_the_topper_is_never_named(self):
        for r in TermResult.objects.all():
            self.assertNotIn("Esha", r.feedback)
            self.assertNotIn("Farid", r.feedback)

    def test_recompute_keeps_edited_feedback_and_rewrites_the_rest(self):
        edited, other = self.result_of(self.students[0]), self.result_of(self.students[1])
        TermResult.objects.filter(pk=edited.pk).update(feedback="Come and see me.", feedback_edited=True)
        TermResult.objects.filter(pk=other.pk).update(feedback="old")
        compute_results(self.term.pk)
        self.assertEqual(self.result_of(self.students[0]).feedback, "Come and see me.")
        self.assertIn("120 out of 200", self.result_of(self.students[1]).feedback)

    def test_computing_one_department_keeps_college_wide_ranks(self):
        TermResult.objects.all().delete()
        self.assertEqual(compute_results(self.term.pk, department_id=self.cse.pk), 5)
        self.assertEqual(self.result_of(self.students[4]).college_rank, 2)


class StudentStatsApiTests(CollegeData, APITestCase):
    def setUp(self):
        compute_results(self.term.pk)
        TermResult.objects.update(status=TermResult.Status.PUBLISHED)

    def stats_for(self, student):
        self.client.force_authenticate(student.user)
        return self.client.get(f"/api/me/stats/?term={self.term.pk}")

    def test_the_payload(self):
        body = self.stats_for(self.students[0]).json()
        self.assertEqual(body["overall"]["percentage"], 50)
        self.assertEqual(body["overall"]["dept_rank"], 5)
        self.assertEqual(body["overall"]["college_size"], 7)
        self.assertEqual(body["topper"]["department"], {"marks": 160, "max": 200, "percentage": 80})
        self.assertEqual(body["topper"]["college"], {"marks": 90, "max": 100, "percentage": 90})
        ds = next(s for s in body["subjects"] if s["subject"] == "Data Structures")
        self.assertEqual((ds["marks"], ds["max"], ds["topper_marks"], ds["dept_rank"]), (60, 100, 80, 3))
        self.assertEqual((ds["mean"], ds["variance"], ds["percentile"]), (66, 64, 30))
        self.assertEqual(body["distribution"]["counts"][5:9], [1, 2, 1, 1])
        self.assertEqual(body["distribution"]["you_bin"], 5)
        self.assertIn("out of 200", body["feedback"])

    def test_a_student_sees_only_their_own_figures(self):
        first = self.stats_for(self.students[0]).json()
        last = self.stats_for(self.students[4]).json()
        self.assertEqual((first["overall"]["total"], last["overall"]["total"]), (100, 160))

    def test_the_response_names_nobody(self):
        raw = self.stats_for(self.students[0]).content.decode()
        for who in ("Bina", "Chetan", "Esha", "Farid", "cse-5", "student.cse005", "roll", "admission"):
            self.assertNotIn(who, raw)
        topper = self.stats_for(self.students[0]).json()["topper"]
        for block in topper.values():
            self.assertEqual(set(block), {"marks", "max", "percentage"})

    def test_drafts_are_hidden_unless_the_college_allows_them(self):
        TermResult.objects.update(status=TermResult.Status.DRAFT)
        self.assertEqual(self.stats_for(self.students[0]).status_code, 404)
        SchoolSetting.objects.create(
            school=self.school, key="result.show_unpublished_to_students", value=True
        )
        self.assertEqual(self.stats_for(self.students[0]).status_code, 200)

    def test_subject_detail_lists_only_my_papers(self):
        self.client.force_authenticate(self.students[0].user)
        body = self.client.get(f"/api/me/subjects/{self.dl.pk}/?term={self.term.pk}").json()
        self.assertEqual(
            [(p["exam_name"], p["marks"]) for p in body["papers"]], [("Midterm", 12), ("End Term", 28)]
        )
        self.assertEqual(self.client.get(f"/api/me/subjects/{self.nt.pk}/").status_code, 404)

    def test_teachers_and_staff_cannot_use_the_student_endpoints(self):
        self.client.force_authenticate(self.teacher)
        for url in ("/api/me/stats/", "/api/me/terms/", "/api/me/subjects/"):
            self.assertEqual(self.client.get(url).status_code, 403)


class TeacherFeedbackApiTests(CollegeData, APITestCase):
    def setUp(self):
        compute_results(self.term.pk)

    def test_the_teacher_sees_their_students_results_and_edits_feedback(self):
        self.client.force_authenticate(self.teacher)
        rows = self.client.get(f"/api/teacher/results/?term={self.term.pk}").json()["results"]
        self.assertEqual(len(rows), 5)
        response = self.client.patch(
            f"/api/results/{rows[0]['id']}/feedback/", {"feedback": "Practise trees."}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        result = TermResult.objects.get(pk=rows[0]["id"])
        self.assertEqual((result.feedback, result.feedback_edited), ("Practise trees.", True))

    def test_feedback_is_limited_and_only_for_assigned_students(self):
        result = self.result_of(self.students[0])
        url = f"/api/results/{result.pk}/feedback/"
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.patch(url, {"feedback": "x" * 1501}, format="json").status_code, 400)
        self.client.force_authenticate(self.ece_teacher)
        self.assertEqual(self.client.patch(url, {"feedback": "no"}, format="json").status_code, 403)
        self.client.force_authenticate(self.students[0].user)
        self.assertEqual(self.client.patch(url, {"feedback": "no"}, format="json").status_code, 403)
