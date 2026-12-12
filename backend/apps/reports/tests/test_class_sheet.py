"""The class teacher's view: every subject's marks side by side, draft report cards, remarks."""

from django.test import override_settings

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from apps.academics.models import (
    AssessmentComponent,
    ExamScheme,
    GradeBand,
    GradeScale,
    Subject,
    TeacherAssignment,
    Term,
)
from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.exams.models import Exam, MarkEntry
from apps.reports.models import TermResult
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"


# Fees and attendance are switched off for the college model; these test the legacy features.
@override_settings(FEATURE_FEES=True, FEATURE_ATTENDANCE=True)
class ClassSheetTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        level = ClassLevel.objects.create(school=s, number=7)
        make = User.objects.create_staff_user
        cls.ct_a = make(school=s, role=Role.CLASS_TEACHER, short_username="cta", password=PASSWORD, first_name="Meena", last_name="Joshi")
        cls.ct_b = make(school=s, role=Role.CLASS_TEACHER, short_username="ctb", password=PASSWORD)
        cls.principal = make(school=s, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD)
        cls.maths_teacher = make(school=s, role=Role.SUBJECT_TEACHER, short_username="maths", password=PASSWORD, first_name="Ramesh", last_name="Bhati")
        cls.parent = make(school=s, role=Role.PARENT, short_username="p1", password=PASSWORD)
        cls.sec_a = Section.objects.create(school=s, class_level=level, name="A", class_teacher=cls.ct_a)
        cls.sec_b = Section.objects.create(school=s, class_level=level, name="B", class_teacher=cls.ct_b)

        scale = GradeScale.objects.create(school=s, name="G", is_default=True)
        for grade, lo, hi, ok in (("A", 80, 100, True), ("B", 50, 79, True), ("E", 0, 49, False)):
            GradeBand.objects.create(school=s, grade_scale=scale, grade=grade, min_percent=lo, max_percent=hi, is_pass=ok)
        scheme = ExamScheme.objects.create(school=s, name="S", academic_year=cls.year, grade_scale=scale)
        scheme.class_levels.add(level)
        cls.term = Term.objects.create(school=s, exam_scheme=scheme, name="Term 1", weight_percent=100)
        cls.pt = AssessmentComponent.objects.create(school=s, term=cls.term, name="PT", code="PT", max_marks=20, sequence=1)
        cls.hy = AssessmentComponent.objects.create(school=s, term=cls.term, name="HY", code="HY", max_marks=80, sequence=2)
        cls.maths = Subject.objects.create(school=s, class_level=level, name="Maths", code="MATH", display_order=1)
        cls.english = Subject.objects.create(school=s, class_level=level, name="English", code="ENG", display_order=2)
        TeacherAssignment.objects.create(school=s, academic_year=cls.year, teacher=cls.maths_teacher, section=cls.sec_a, subject=cls.maths)

        cls.exams = {}
        for section in (cls.sec_a, cls.sec_b):
            for subject in (cls.maths, cls.english):
                for component in (cls.pt, cls.hy):
                    cls.exams[(section.pk, subject.pk, component.pk)] = Exam.objects.create(
                        school=s, academic_year=cls.year, component=component, section=section, subject=subject
                    )

        cls.kids_a, cls.kids_b = [], []
        for roll, name in enumerate(("Asha", "Bhanu", "Chetan"), start=1):
            st = Student.objects.create(school=s, admission_number=f"A-{roll}", first_name=name, last_name="Test")
            cls.kids_a.append(Enrolment.objects.create(school=s, student=st, academic_year=cls.year, section=cls.sec_a, roll_number=roll))
        st = Student.objects.create(school=s, admission_number="B-1", first_name="Dev", last_name="Other")
        cls.kids_b.append(Enrolment.objects.create(school=s, student=st, academic_year=cls.year, section=cls.sec_b, roll_number=1))

    def mark(self, section, subject, component, enrolment, value=None, absent=False):
        MarkEntry.objects.create(
            school=self.school,
            exam=self.exams[(section.pk, subject.pk, component.pk)],
            enrolment=enrolment,
            marks_obtained=None if absent else value,
            is_absent=absent,
        )

    def fill(self, section, enrolments, maths=(15, 60), english=(10, 50)):
        for e in enrolments:
            self.mark(section, self.maths, self.pt, e, maths[0])
            self.mark(section, self.maths, self.hy, e, maths[1])
            self.mark(section, self.english, self.pt, e, english[0])
            self.mark(section, self.english, self.hy, e, english[1])

    def sheet(self, user, **params):
        self.client.force_authenticate(user)
        return self.client.get("/api/class/sheet/", {"term": self.term.pk, **params})

    # --- the side-by-side sheet ------------------------------------------------

    def test_class_teacher_sees_every_subject_for_every_student(self):
        self.fill(self.sec_a, self.kids_a)
        data = self.sheet(self.ct_a).json()
        self.assertEqual(data["section"]["label"], str(self.sec_a))
        self.assertEqual([s["name"] for s in data["subjects"]], ["Maths", "English"])
        self.assertEqual([s["name"] for s in data["students"]], ["Asha Test", "Bhanu Test", "Chetan Test"])
        first = data["students"][0]["cells"]
        self.assertEqual(first[str(self.maths.pk)]["obtained"], "75.00")
        self.assertEqual(first[str(self.english.pk)]["obtained"], "60.00")
        self.assertTrue(first[str(self.maths.pk)]["complete"])
        self.assertEqual(data["subject_max"], "100.00")

    def test_each_subject_shows_its_teacher_and_how_much_is_in(self):
        for e in self.kids_a:
            self.mark(self.sec_a, self.maths, self.pt, e, 10)
            self.mark(self.sec_a, self.maths, self.hy, e, 50)
        self.mark(self.sec_a, self.english, self.pt, self.kids_a[0], 9)  # only one component, one child
        subjects = {s["name"]: s for s in self.sheet(self.ct_a).json()["subjects"]}
        self.assertEqual((subjects["Maths"]["teacher"], subjects["Maths"]["students_complete"], subjects["Maths"]["students_total"]),
                         ("Ramesh Bhati", 3, 3))
        self.assertEqual((subjects["English"]["teacher"], subjects["English"]["students_complete"]), (None, 0))

    def test_missing_and_absent_marks_are_told_apart(self):
        e1, e2, e3 = self.kids_a
        self.mark(self.sec_a, self.maths, self.pt, e1, 12)  # half in
        self.mark(self.sec_a, self.maths, self.pt, e2, absent=True)
        self.mark(self.sec_a, self.maths, self.hy, e2, absent=True)
        cells = [s["cells"][str(self.maths.pk)] for s in self.sheet(self.ct_a).json()["students"]]
        self.assertEqual((cells[0]["obtained"], cells[0]["complete"], cells[0]["absent"]), ("12.00", False, False))
        self.assertEqual((cells[1]["complete"], cells[1]["absent"]), (True, True))
        self.assertEqual((cells[2]["obtained"], cells[2]["complete"]), (None, False))

    def test_only_the_students_of_that_section_appear(self):
        names = [s["name"] for s in self.sheet(self.ct_a).json()["students"]]
        self.assertNotIn("Dev Other", names)

    def test_class_teacher_defaults_to_their_own_section_and_cannot_open_anothers(self):
        self.assertEqual(self.sheet(self.ct_b).json()["section"]["id"], self.sec_b.pk)
        self.assertEqual([s["id"] for s in self.sheet(self.ct_a).json()["sections"]], [self.sec_a.pk])
        self.assertEqual(self.sheet(self.ct_b, section=self.sec_a.pk).status_code, 403)
        self.assertEqual(self.sheet(self.ct_a, section="abc").status_code, 403)

    def test_principal_may_open_any_section(self):
        self.assertEqual(self.sheet(self.principal, section=self.sec_b.pk).status_code, 200)
        self.assertEqual(len(self.sheet(self.principal).json()["sections"]), 2)

    def test_other_roles_are_refused(self):
        for user in (self.maths_teacher, self.parent):
            self.assertEqual(self.sheet(user).status_code, 403, user.role)

    def test_a_class_teacher_with_no_section_is_told_so(self):
        spare = User.objects.create_staff_user(school=self.school, role=Role.CLASS_TEACHER, short_username="spare", password=PASSWORD)
        self.assertEqual(self.sheet(spare).status_code, 403)

    # --- making the report cards -----------------------------------------------

    def compute(self, user, section):
        self.client.force_authenticate(user)
        return self.client.post("/api/class/compute/", {"term": self.term.pk, "section": section.pk}, format="json")

    def test_class_teacher_makes_report_cards_for_their_section_only(self):
        self.fill(self.sec_a, self.kids_a)
        self.fill(self.sec_b, self.kids_b)
        response = self.compute(self.ct_a, self.sec_a)
        self.assertEqual((response.status_code, response.json()["computed"]), (200, 3))
        self.assertEqual(TermResult.objects.filter(enrolment__section=self.sec_a).count(), 3)
        self.assertFalse(TermResult.objects.filter(enrolment__section=self.sec_b).exists())
        data = self.sheet(self.ct_a).json()
        result = data["students"][0]["result"]
        self.assertEqual((result["status"], result["total_obtained"], result["percent"], result["grade"]),
                         ("draft", "135.00", "67.50", "B"))
        self.assertEqual(data["results_made"], 3)

    def test_a_class_teacher_cannot_make_another_sections_report_cards(self):
        self.fill(self.sec_a, self.kids_a)
        self.assertEqual(self.compute(self.ct_b, self.sec_a).status_code, 403)
        self.assertFalse(TermResult.objects.exists())

    def test_subject_teachers_cannot_make_report_cards(self):
        self.assertEqual(self.compute(self.maths_teacher, self.sec_a).status_code, 403)

    def test_making_them_again_picks_up_late_marks_and_leaves_published_cards_alone(self):
        self.fill(self.sec_a, self.kids_a[:2])
        self.compute(self.ct_a, self.sec_a)
        TermResult.objects.filter(enrolment=self.kids_a[0]).update(status=TermResult.Status.PUBLISHED, percent=99)
        self.fill(self.sec_a, self.kids_a[2:])
        self.compute(self.ct_a, self.sec_a)
        self.assertEqual(TermResult.objects.get(enrolment=self.kids_a[0]).percent, 99)
        self.assertEqual(TermResult.objects.get(enrolment=self.kids_a[2]).outcome, TermResult.Outcome.PASS)

    def test_incomplete_marks_show_as_incomplete_not_as_a_fail(self):
        self.mark(self.sec_a, self.maths, self.pt, self.kids_a[0], 10)
        self.compute(self.ct_a, self.sec_a)
        self.assertEqual(TermResult.objects.get(enrolment=self.kids_a[0]).outcome, TermResult.Outcome.INCOMPLETE)

    def test_principals_whole_school_compute_is_unchanged(self):
        self.fill(self.sec_a, self.kids_a)
        self.fill(self.sec_b, self.kids_b)
        self.client.force_authenticate(self.principal)
        r = self.client.post("/api/results/compute/", {"term": self.term.pk}, format="json")
        self.assertEqual(r.json()["computed"], 4)

    # --- remarks ---------------------------------------------------------------

    def remark(self, user, result, text):
        self.client.force_authenticate(user)
        return self.client.post(f"/api/class/remark/{result.pk}/", {"remark": text}, format="json")

    def make_results(self):
        self.fill(self.sec_a, self.kids_a)
        self.compute(self.ct_a, self.sec_a)
        return TermResult.objects.get(enrolment=self.kids_a[0])

    def test_class_teacher_writes_a_remark_that_reaches_the_report_card(self):
        result = self.make_results()
        r = self.remark(self.ct_a, result, "  Very hard working.  ")
        self.assertEqual((r.status_code, r.json()["remark"]), (200, "Very hard working."))
        self.client.force_authenticate(self.principal)
        card = self.client.get(f"/api/results/{result.pk}/report-card/").json()
        self.assertEqual(card["remark"], "Very hard working.")
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.REMARK_CHANGED).count(), 1)

    def test_a_remark_survives_making_the_report_cards_again(self):
        result = self.make_results()
        self.remark(self.ct_a, result, "Keep it up.")
        self.compute(self.ct_a, self.sec_a)
        self.assertEqual(TermResult.objects.get(enrolment=self.kids_a[0]).class_teacher_remark, "Keep it up.")

    def test_a_published_report_cards_remark_cannot_change(self):
        result = self.make_results()
        self.remark(self.ct_a, result, "Original.")
        TermResult.objects.filter(pk=result.pk).update(status=TermResult.Status.PUBLISHED)
        r = self.remark(self.ct_a, result, "Edited later.")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(TermResult.objects.get(pk=result.pk).class_teacher_remark, "Original.")

    def test_another_class_teacher_cannot_write_the_remark(self):
        result = self.make_results()
        self.assertEqual(self.remark(self.ct_b, result, "Hello").status_code, 403)
        self.assertEqual(self.remark(self.maths_teacher, result, "Hello").status_code, 403)
        self.assertEqual(TermResult.objects.get(pk=result.pk).class_teacher_remark, "")

    def test_remark_length_and_unknown_results_are_checked(self):
        result = self.make_results()
        self.assertEqual(self.remark(self.ct_a, result, "x" * 301).status_code, 400)
        self.client.force_authenticate(self.ct_a)
        self.assertEqual(self.client.post("/api/class/remark/99999/", {"remark": "hi"}, format="json").status_code, 404)

    def test_a_remark_can_be_cleared(self):
        result = self.make_results()
        self.remark(self.ct_a, result, "Hello")
        self.assertEqual(self.remark(self.ct_a, result, "").status_code, 200)
        self.assertEqual(TermResult.objects.get(pk=result.pk).class_teacher_remark, "")

    def test_class_teacher_can_record_and_update_attendance(self):
        enrolment = self.kids_a[0]
        self.client.force_authenticate(self.ct_a)
        r = self.client.post(
            f"/api/class/attendance/{enrolment.pk}/",
            {"month": 11, "year": 2026, "working_days": 24, "days_present": 22},
            format="json",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["days_present"], 22)
        self.assertEqual(r.json()["working_days"], 24)
        # Updating the same month overwrites rather than duplicating
        r2 = self.client.post(
            f"/api/class/attendance/{enrolment.pk}/",
            {"month": 11, "year": 2026, "working_days": 24, "days_present": 23},
            format="json",
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["days_present"], 23)

    def test_attendance_rejects_invalid_days_and_wrong_section(self):
        enrolment = self.kids_a[0]
        self.client.force_authenticate(self.ct_a)
        r = self.client.post(
            f"/api/class/attendance/{enrolment.pk}/",
            {"month": 11, "year": 2026, "working_days": 20, "days_present": 25},
            format="json",
        )
        self.assertEqual(r.status_code, 400)
        self.client.force_authenticate(self.ct_b)
        r_forbidden = self.client.post(
            f"/api/class/attendance/{enrolment.pk}/",
            {"month": 11, "year": 2026, "working_days": 20, "days_present": 18},
            format="json",
        )
        self.assertEqual(r_forbidden.status_code, 403)
