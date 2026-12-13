"""School setup: session, subjects, exam structure, and creating the exam papers."""

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    TeacherAssignment,
)
from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.exams.models import Exam
from apps.schools.models import AcademicYear, ClassLevel, School, Section

User = get_user_model()
PASSWORD = "x-12345678ab"

TERMS = [
    {
        "name": "Term 1",
        "weight_percent": "50",
        "components": [{"name": "Periodic Test", "max_marks": "20"}, {"name": "Half Yearly Exam", "max_marks": "80"}],
    },
    {
        "name": "Term 2",
        "weight_percent": "50",
        "components": [{"name": "Periodic Test", "max_marks": "20"}, {"name": "Annual Exam", "max_marks": "80"}],
    },
]


class SetupTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha School", code="alpha")
        cls.level6 = ClassLevel.objects.create(school=s, number=6)
        cls.level7 = ClassLevel.objects.create(school=s, number=7)
        cls.sec6a = Section.objects.create(school=s, class_level=cls.level6, name="A")
        cls.sec7a = Section.objects.create(school=s, class_level=cls.level7, name="A")
        cls.sec7b = Section.objects.create(school=s, class_level=cls.level7, name="B")
        make = User.objects.create_staff_user
        cls.principal = make(school=s, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD)
        cls.admin = make(school=s, role=Role.ADMIN, short_username="admin", password=PASSWORD)
        cls.teacher = make(school=s, role=Role.SUBJECT_TEACHER, short_username="t1", password=PASSWORD)
        cls.accountant = make(school=s, role=Role.ACCOUNTANT, short_username="acc", password=PASSWORD)
        cls.parent = make(school=s, role=Role.PARENT, short_username="p1", password=PASSWORD)

    def post(self, path, body=None, user=None):
        self.client.force_authenticate(user or self.principal)
        return self.client.post(f"/api/setup/{path}", body or {}, format="json")

    def get_status(self, user=None):
        self.client.force_authenticate(user or self.principal)
        return self.client.get("/api/setup/").json()

    # helpers that do each step through the API
    def make_year(self):
        r = self.post("year/", {"start_date": "2026-04-01", "end_date": "2027-03-31"})
        self.assertEqual(r.status_code, 201, r.content)

    def make_subjects(self, names=("English", "Mathematics")):
        r = self.post("subjects/", {"class_levels": [self.level6.pk, self.level7.pk], "subjects": list(names)})
        self.assertIn(r.status_code, (200, 201), r.content)
        return r.json()

    def make_scheme(self, levels=None, terms=None):
        return self.post(
            "scheme/",
            {"class_levels": [lv.pk for lv in (levels or [self.level6, self.level7])], "terms": terms or TERMS},
        )

    # --- who may use it --------------------------------------------------------

    def test_only_principal_and_admin_may_use_setup(self):
        for user in (self.teacher, self.accountant, self.parent):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/setup/").status_code, 403, user.role)
            for path in ("year/", "subjects/", "scheme/", "papers/"):
                self.assertEqual(self.post(path, {}, user).status_code, 403, (user.role, path))
        self.assertEqual(self.get_status(self.admin)["year"], None)

    def test_anonymous_is_refused(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/setup/").status_code, (401, 403))

    # --- step 1: the session ---------------------------------------------------

    def test_creating_the_academic_year_makes_it_current(self):
        self.make_year()
        year = AcademicYear.objects.get(school=self.school)
        self.assertEqual((year.name, year.is_current), ("2026-27", True))
        self.assertEqual(self.get_status()["year"]["name"], "2026-27")
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.SCHOOL_SETUP).exists())

    def test_a_second_current_year_is_refused(self):
        self.make_year()
        r = self.post("year/", {"start_date": "2027-04-01", "end_date": "2028-03-31"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(AcademicYear.objects.filter(school=self.school).count(), 1)

    def test_year_dates_must_describe_about_a_year(self):
        for start, end in (("2026-04-01", "2026-05-01"), ("2027-03-31", "2026-04-01"), ("2020-01-01", "2026-01-01")):
            r = self.post("year/", {"start_date": start, "end_date": end})
            self.assertEqual(r.status_code, 400, (start, end))
        self.assertFalse(AcademicYear.objects.exists())

    # --- step 2: subjects ------------------------------------------------------

    def test_subjects_are_added_to_each_chosen_class(self):
        result = self.make_subjects(("English", "Mathematics", "Social Science"))
        self.assertEqual(result, {"created": 6, "skipped": 0})
        self.assertEqual(Subject.objects.filter(school=self.school, class_level=self.level7).count(), 3)
        codes = list(Subject.objects.filter(class_level=self.level7).values_list("code", flat=True))
        self.assertEqual(len(codes), len(set(codes)))

    def test_adding_the_same_subjects_again_changes_nothing(self):
        self.make_subjects(("English", "Mathematics"))
        again = self.make_subjects(("english", "MATHEMATICS", "Hindi"))
        self.assertEqual(again, {"created": 2, "skipped": 4})
        self.assertEqual(Subject.objects.filter(school=self.school).count(), 6)

    def test_subject_codes_stay_unique_for_look_alike_names(self):
        self.post("subjects/", {"class_levels": [self.level7.pk], "subjects": ["Social Science", "Social-Science!", "Social Studies"]})
        codes = list(Subject.objects.filter(class_level=self.level7).values_list("code", flat=True))
        self.assertEqual(len(codes), len(set(codes)))

    def test_blank_and_oversized_subject_lists_are_refused(self):
        self.assertEqual(self.post("subjects/", {"class_levels": [self.level7.pk], "subjects": ["  ", ""]}).status_code, 400)
        many = [f"Subject {i}" for i in range(31)]
        self.assertEqual(self.post("subjects/", {"class_levels": [self.level7.pk], "subjects": many}).status_code, 400)
        self.assertFalse(Subject.objects.exists())

    def test_spreadsheet_formula_characters_are_stripped_from_subject_names(self):
        self.post("subjects/", {"class_levels": [self.level7.pk], "subjects": ["=SUM(A1)", "+Maths"]})
        names = set(Subject.objects.values_list("name", flat=True))
        self.assertFalse(any(n[0] in "=+-@" for n in names), names)

    def test_another_schools_class_cannot_be_used(self):
        other = School.objects.create(name="Beta", code="beta")
        theirs = ClassLevel.objects.create(school=other, number=7)
        r = self.post("subjects/", {"class_levels": [theirs.pk], "subjects": ["English"]})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Subject.objects.exists())

    # --- step 3: exam structure ------------------------------------------------

    def test_exam_structure_needs_a_current_year(self):
        self.assertEqual(self.make_scheme().status_code, 409)
        self.assertFalse(ExamScheme.objects.exists())

    def test_exam_structure_is_created_with_terms_components_and_grading(self):
        self.make_year()
        r = self.make_scheme()
        self.assertEqual(r.status_code, 201, r.content)
        scheme = ExamScheme.objects.get()
        self.assertEqual([t.name for t in scheme.terms.all()], ["Term 1", "Term 2"])
        self.assertEqual(scheme.total_term_weight, 100)
        self.assertEqual(sorted(scheme.class_levels.values_list("number", flat=True)), [6, 7])
        term1 = scheme.terms.get(sequence=1)
        self.assertEqual([(c.name, int(c.max_marks)) for c in term1.components.all()],
                         [("Periodic Test", 20), ("Half Yearly Exam", 80)])
        self.assertEqual(GradeScale.objects.get().bands.count(), 8)

    def test_an_existing_grade_scale_is_reused_not_duplicated(self):
        self.make_year()
        GradeScale.objects.create(school=self.school, name="Mine", is_default=True)
        self.make_scheme(levels=[self.level6])
        self.make_scheme(levels=[self.level7], terms=TERMS)
        self.assertEqual(GradeScale.objects.count(), 1)

    def test_term_weights_must_total_one_hundred(self):
        self.make_year()
        bad = [dict(TERMS[0], weight_percent="60"), TERMS[1]]
        r = self.make_scheme(terms=bad)
        self.assertEqual(r.status_code, 400)
        self.assertIn("100%", r.json()["detail"])
        self.assertFalse(ExamScheme.objects.exists())

    def test_duplicate_term_or_exam_names_are_refused(self):
        self.make_year()
        self.assertEqual(self.make_scheme(terms=[TERMS[0], dict(TERMS[1], name="term 1")]).status_code, 400)
        twice = dict(TERMS[0], components=[{"name": "Test", "max_marks": "50"}, {"name": "test", "max_marks": "50"}])
        self.assertEqual(self.make_scheme(terms=[dict(twice, weight_percent="100")]).status_code, 400)
        self.assertFalse(ExamScheme.objects.exists())

    def test_nonsense_marks_are_refused(self):
        self.make_year()
        for bad in ("0", "-5", "abc", "100000"):
            terms = [dict(TERMS[0], weight_percent="100", components=[{"name": "T", "max_marks": bad}])]
            self.assertEqual(self.make_scheme(terms=terms).status_code, 400, bad)

    def test_a_class_cannot_get_two_exam_structures(self):
        self.make_year()
        self.assertEqual(self.make_scheme(levels=[self.level6]).status_code, 201)
        r = self.make_scheme(levels=[self.level6, self.level7])
        self.assertEqual(r.status_code, 409)
        self.assertIn("already has", r.json()["detail"])
        self.assertEqual(ExamScheme.objects.count(), 1)

    def test_the_other_classes_can_be_added_afterwards(self):
        self.make_year()
        self.assertEqual(self.make_scheme(levels=[self.level6]).status_code, 201)
        r = self.post("scheme/", {"name": "Senior", "class_levels": [self.level7.pk], "terms": TERMS})
        self.assertEqual(r.status_code, 201, r.content)
        classes = {c["number"]: c["scheme"] for c in self.get_status()["classes"]}
        self.assertEqual(classes[7], "Senior")

    # --- step 4: the papers ----------------------------------------------------

    def ready(self):
        self.make_year()
        self.make_subjects()
        self.assertEqual(self.make_scheme().status_code, 201)

    def test_papers_are_made_for_every_section_subject_and_exam(self):
        self.ready()
        before = self.get_status()
        # 6-A: 1 section; 7-A and 7-B: 2 sections; 2 subjects; 2 terms x 2 exams = 4 components
        expected = (1 + 2) * 2 * 4
        self.assertEqual(before["papers_missing"], expected)
        r = self.post("papers/")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["created"], expected)
        self.assertEqual(Exam.objects.count(), expected)
        self.assertEqual(self.get_status()["papers_missing"], 0)
        # every paper is a sensible one: right subject for the section's class
        for exam in Exam.objects.select_related("subject", "section"):
            self.assertEqual(exam.subject.class_level_id, exam.section.class_level_id)

    def test_running_it_twice_never_duplicates(self):
        self.ready()
        self.post("papers/")
        r = self.post("papers/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["created"], r.json()["already_there"]), (0, Exam.objects.count()))

    def test_papers_can_be_made_for_one_term_only(self):
        self.ready()
        term1 = self.get_status()["schemes"][0]["terms"][0]["id"]
        r = self.post("papers/", {"term": term1})
        self.assertEqual(r.json()["created"], (1 + 2) * 2 * 2)
        remaining = self.get_status()["schemes"][0]["terms"]
        self.assertEqual([t["papers_missing"] for t in remaining], [0, 12])

    def test_an_unknown_term_is_not_found(self):
        self.ready()
        self.assertEqual(self.post("papers/", {"term": 99999}).status_code, 404)

    def test_papers_need_the_year_and_the_structure(self):
        self.assertEqual(self.post("papers/").status_code, 409)
        self.make_year()
        r = self.post("papers/")
        self.assertEqual((r.status_code, r.json()["created"]), (200, 0))

    def test_a_class_without_subjects_is_reported_not_silently_skipped(self):
        self.make_year()
        self.post("subjects/", {"class_levels": [self.level7.pk], "subjects": ["English"]})
        self.make_scheme()
        r = self.post("papers/")
        self.assertTrue(any("Semester 6" in w and "no subjects" in w for w in r.json()["warnings"]), r.json())
        self.assertFalse(Exam.objects.filter(section__class_level=self.level6).exists())

    def test_co_scholastic_and_retired_subjects_get_no_papers(self):
        self.ready()
        Subject.objects.create(school=self.school, class_level=self.level7, name="Art", code="ART",
                               kind=Subject.Kind.CO_SCHOLASTIC)
        Subject.objects.filter(class_level=self.level7, name="English").update(is_active=False)
        self.post("papers/")
        names = set(Exam.objects.filter(section__class_level=self.level7).values_list("subject__name", flat=True))
        self.assertEqual(names, {"Mathematics"})

    def test_a_section_added_later_is_picked_up_by_the_next_run(self):
        self.ready()
        self.post("papers/")
        Section.objects.create(school=self.school, class_level=self.level7, name="C")
        self.assertEqual(self.get_status()["papers_missing"], 2 * 4)
        self.assertEqual(self.post("papers/").json()["created"], 2 * 4)

    def test_other_schools_get_no_papers_from_this_run(self):
        other = School.objects.create(name="Beta", code="beta")
        level = ClassLevel.objects.create(school=other, number=7)
        Section.objects.create(school=other, class_level=level, name="A")
        Subject.objects.create(school=other, class_level=level, name="English", code="ENG")
        self.ready()
        self.post("papers/")
        self.assertFalse(Exam.objects.filter(school=other).exists())
        self.assertTrue(Exam.objects.filter(school=self.school).exists())

    def test_end_to_end_papers_then_teacher_chooses_class_then_can_enter_marks(self):
        self.ready()
        self.post("papers/")
        term = self.get_status()["schemes"][0]["terms"][0]["id"]
        maths7 = Subject.objects.get(class_level=self.level7, name="Mathematics")

        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get("/api/exams/", {"term": term, "mine": "1"}).json()["results"], [])
        r = self.client.post("/api/teaching/", {"section": self.sec7a.pk, "subject": maths7.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        mine = self.client.get("/api/exams/", {"term": term, "mine": "1"}).json()["results"]
        self.assertEqual({e["subject"] for e in mine}, {"Mathematics"})
        self.assertEqual({e["section"] for e in mine}, {str(self.sec7a)})
        self.assertTrue(all(e["can_edit"] for e in mine))
        self.assertEqual(TeacherAssignment.objects.count(), 1)

    def test_status_lists_classes_with_their_counts(self):
        self.make_subjects(("English",))
        classes = {c["number"]: c for c in self.get_status()["classes"]}
        self.assertEqual((classes[7]["sections"], classes[7]["subjects"], classes[7]["scheme"]), (2, 1, None))

    def test_papers_get_a_part_and_the_default_scale_gets_grade_points(self):
        self.make_year()
        self.make_subjects()
        terms = [
            {
                "name": "Term 1",
                "weight_percent": "100",
                "components": [
                    {"name": "Midterm", "max_marks": "30"},
                    {"name": "Final", "max_marks": "70"},
                    # A name the guess cannot read, so the college says what it is.
                    {"name": "Viva", "max_marks": "20", "part": "practical"},
                ],
            }
        ]
        self.assertEqual(self.make_scheme(terms=terms).status_code, 201)
        parts = dict(AssessmentComponent.objects.values_list("name", "part"))
        self.assertEqual(parts, {"Midterm": "internal", "Final": "external", "Viva": "practical"})
        points = dict(GradeBand.objects.filter(school=self.school).values_list("grade", "grade_point"))
        self.assertEqual((points["A1"], points["D"], points["E"]), (10, 4, 0))
        self.assertNotIn("CBSE", GradeScale.objects.get(school=self.school).name)
