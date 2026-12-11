"""What teachers may see: their own classes, never the whole school's students or guardians."""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeScale,
    Subject,
    TeacherAssignment,
    Term,
)
from apps.accounts.constants import Role
from apps.exams.models import Exam
from apps.reports.models import TermResult
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"


class TeacherVisibilityTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        cls.old_year = AcademicYear.objects.create(
            school=s, name="2025-26", start_date="2025-04-01", end_date="2026-03-31", is_current=False
        )
        level = ClassLevel.objects.create(school=s, number=7)
        make = User.objects.create_staff_user
        cls.ct_a = make(school=s, role=Role.CLASS_TEACHER, short_username="cta", password=PASSWORD)
        cls.ct_b = make(school=s, role=Role.CLASS_TEACHER, short_username="ctb", password=PASSWORD)
        cls.maths_teacher = make(school=s, role=Role.SUBJECT_TEACHER, short_username="maths", password=PASSWORD)
        cls.principal = make(school=s, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD)
        cls.accountant = make(school=s, role=Role.ACCOUNTANT, short_username="acc", password=PASSWORD)
        cls.sec_a = Section.objects.create(school=s, class_level=level, name="A", class_teacher=cls.ct_a)
        cls.sec_b = Section.objects.create(school=s, class_level=level, name="B", class_teacher=cls.ct_b)
        cls.sec_c = Section.objects.create(school=s, class_level=level, name="C")

        cls.maths = Subject.objects.create(school=s, class_level=level, name="Maths", code="MATH")
        cls.english = Subject.objects.create(school=s, class_level=level, name="English", code="ENG")
        # The subject teacher teaches Maths in 7-B only. 7-A's class teacher also teaches English in 7-B.
        TeacherAssignment.objects.create(school=s, academic_year=cls.year, teacher=cls.maths_teacher, section=cls.sec_b, subject=cls.maths)
        TeacherAssignment.objects.create(school=s, academic_year=cls.year, teacher=cls.ct_a, section=cls.sec_b, subject=cls.english)

        cls.enrol = {}
        for key, section in (("a", cls.sec_a), ("b", cls.sec_b), ("c", cls.sec_c)):
            st = Student.objects.create(
                school=s, admission_number=f"S-{key}", first_name=f"Kid{key.upper()}",
                guardian_name=f"Parent {key}", guardian_phone=f"98000000{ord(key)}", guardian_email=f"{key}@example.com",
            )
            cls.enrol[key] = Enrolment.objects.create(school=s, student=st, academic_year=cls.year, section=section, roll_number=1)
        # A child who left 7-A: enrolled there last year only.
        left = Student.objects.create(school=s, admission_number="S-old", first_name="Gone", guardian_phone="9111111111")
        Enrolment.objects.create(school=s, student=left, academic_year=cls.old_year, section=cls.sec_a, roll_number=9)

        scale = GradeScale.objects.create(school=s, name="G")
        scheme = ExamScheme.objects.create(school=s, name="S", academic_year=cls.year, grade_scale=scale)
        scheme.class_levels.add(level)
        cls.term = Term.objects.create(school=s, exam_scheme=scheme, name="Term 1", weight_percent=100)
        component = AssessmentComponent.objects.create(school=s, term=cls.term, name="HY", code="HY", max_marks=80)
        cls.exams = {}
        for section in (cls.sec_a, cls.sec_b, cls.sec_c):
            for subject in (cls.maths, cls.english):
                cls.exams[(section.pk, subject.pk)] = Exam.objects.create(
                    school=s, academic_year=cls.year, component=component, section=section, subject=subject
                )
        for e in cls.enrol.values():
            TermResult.objects.create(school=s, academic_year=cls.year, enrolment=e, term=cls.term)

    def names(self, user, path="/api/students/"):
        self.client.force_authenticate(user)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.content)
        return {row["first_name"] for row in response.json()["results"]}

    # --- the student list --------------------------------------------------------

    def test_class_teacher_sees_own_section_and_the_sections_they_teach_in(self):
        self.assertEqual(self.names(self.ct_a), {"KidA", "KidB"})  # own 7-A, plus English in 7-B
        self.assertEqual(self.names(self.ct_b), {"KidB"})

    def test_subject_teacher_sees_only_the_sections_they_teach(self):
        self.assertEqual(self.names(self.maths_teacher), {"KidB"})

    def test_principal_and_accountant_see_everyone(self):
        for user in (self.principal, self.accountant):
            self.assertEqual(self.names(user), {"KidA", "KidB", "KidC", "Gone"})

    def test_a_child_enrolled_only_in_a_past_year_is_not_shown_to_teachers(self):
        self.assertNotIn("Gone", self.names(self.ct_a))

    def test_teachers_never_get_guardian_phone_or_email_from_the_list(self):
        self.client.force_authenticate(self.ct_a)
        row = self.client.get("/api/students/").json()["results"][0]
        self.assertNotIn("guardian_phone", row)
        self.assertNotIn("guardian_email", row)
        self.assertIn("guardian_name", row)
        self.client.force_authenticate(self.principal)
        row = self.client.get("/api/students/").json()["results"][0]
        self.assertTrue(row["guardian_phone"])

    def test_a_student_outside_a_teachers_classes_is_not_found(self):
        self.client.force_authenticate(self.maths_teacher)
        hidden = self.enrol["a"].student
        self.assertEqual(self.client.get(f"/api/students/{hidden.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/students/{self.enrol['b'].student.pk}/").status_code, 200)

    def test_search_stays_inside_the_teachers_classes(self):
        self.client.force_authenticate(self.maths_teacher)
        rows = self.client.get("/api/students/", {"search": "Kid"}).json()["results"]
        self.assertEqual({r["first_name"] for r in rows}, {"KidB"})

    def test_enrolment_list_is_limited_the_same_way(self):
        self.client.force_authenticate(self.maths_teacher)
        rows = self.client.get("/api/enrolments/").json()["results"]
        self.assertEqual({r["student_name"] for r in rows}, {"KidB"})

    # --- results, parent-meeting sheet and admit cards ------------------------------

    def results(self, user):
        self.client.force_authenticate(user)
        response = self.client.get("/api/results/", {"term": self.term.pk})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_class_teacher_sees_only_their_own_sections_results(self):
        data = self.results(self.ct_a)
        self.assertEqual([r["student"] for r in data["results"]], ["KidA"])
        self.assertEqual(sum(data["counts"].values()), 1)

    def test_subject_teacher_has_no_results(self):
        self.assertEqual(self.results(self.maths_teacher)["results"], [])

    def test_principal_sees_all_results(self):
        self.assertEqual(len(self.results(self.principal)["results"]), 3)

    def test_a_class_teacher_cannot_open_another_sections_report_card(self):
        other = TermResult.objects.get(enrolment=self.enrol["b"])
        own = TermResult.objects.get(enrolment=self.enrol["a"])
        self.client.force_authenticate(self.ct_a)
        self.assertEqual(self.client.get(f"/api/results/{other.pk}/report-card/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/results/{own.pk}/report-card/").status_code, 200)
        self.client.force_authenticate(self.principal)
        self.assertEqual(self.client.get(f"/api/results/{other.pk}/report-card/").status_code, 200)

    def ptm(self, user, section):
        self.client.force_authenticate(user)
        return self.client.get("/api/results/ptm/", {"term": self.term.pk, "section": section.pk})

    def test_parent_meeting_sheet_is_for_the_class_teachers_own_section_only(self):
        r = self.ptm(self.ct_a, self.sec_a)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["rows"][0]["guardian_phone"])
        self.assertEqual(self.ptm(self.ct_a, self.sec_b).status_code, 403)
        self.assertEqual(self.ptm(self.maths_teacher, self.sec_b).status_code, 403)
        self.assertEqual(self.ptm(self.principal, self.sec_b).status_code, 200)

    def test_admit_cards_follow_the_same_rule(self):
        self.client.force_authenticate(self.ct_a)
        self.assertEqual(self.client.get("/api/results/admit-cards/", {"term": self.term.pk, "section": self.sec_a.pk}).status_code, 200)
        self.assertEqual(self.client.get("/api/results/admit-cards/", {"term": self.term.pk, "section": self.sec_b.pk}).status_code, 403)

    # --- "my papers" and the session ----------------------------------------------

    def test_class_teachers_my_papers_include_their_own_sections_papers(self):
        self.client.force_authenticate(self.ct_a)
        rows = self.client.get("/api/exams/", {"term": self.term.pk, "mine": "1"}).json()["results"]
        got = {(r["section_id"], r["subject"]) for r in rows}
        # Both 7-A papers (own section) and English in 7-B (taught), nothing else.
        self.assertEqual(got, {(self.sec_a.pk, "Maths"), (self.sec_a.pk, "English"), (self.sec_b.pk, "English")})
        self.assertTrue(all(r["can_edit"] for r in rows))

    def test_subject_teachers_my_papers_are_only_what_they_teach(self):
        self.client.force_authenticate(self.maths_teacher)
        rows = self.client.get("/api/exams/", {"term": self.term.pk, "mine": "1"}).json()["results"]
        self.assertEqual({(r["section_id"], r["subject"]) for r in rows}, {(self.sec_b.pk, "Maths")})

    def test_session_says_which_section_a_class_teacher_is_in_charge_of(self):
        self.client.force_authenticate(self.ct_a)
        user = self.client.get("/api/auth/session/").json()["user"]
        self.assertEqual(user["class_sections"], [{"id": self.sec_a.pk, "label": str(self.sec_a)}])
        for other in (self.maths_teacher, self.principal):
            self.client.force_authenticate(other)
            self.assertEqual(self.client.get("/api/auth/session/").json()["user"]["class_sections"], [])
