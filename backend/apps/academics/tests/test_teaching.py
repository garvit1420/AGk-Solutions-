"""Teachers choosing the classes they teach."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.db.models.query import QuerySet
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
from apps.audit.models import AuditLog
from apps.exams.models import Exam
from apps.schools.models import AcademicYear, ClassLevel, Enrolment, School, Section, Student

User = get_user_model()
PASSWORD = "x-12345678ab"
URL = "/api/teaching/"


class TeachingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = s = School.objects.create(name="Alpha", code="alpha")
        cls.year = AcademicYear.objects.create(
            school=s, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        cls.level7 = ClassLevel.objects.create(school=s, number=7)
        cls.level8 = ClassLevel.objects.create(school=s, number=8)
        cls.sec7a = Section.objects.create(school=s, class_level=cls.level7, name="A")
        cls.sec7b = Section.objects.create(school=s, class_level=cls.level7, name="B")
        cls.sec8a = Section.objects.create(school=s, class_level=cls.level8, name="A")
        cls.maths7 = Subject.objects.create(school=s, class_level=cls.level7, name="Maths", code="MATH")
        cls.english7 = Subject.objects.create(school=s, class_level=cls.level7, name="English", code="ENG")
        cls.science8 = Subject.objects.create(school=s, class_level=cls.level8, name="Science", code="SCI")
        cls.retired7 = Subject.objects.create(
            school=s, class_level=cls.level7, name="Old Drawing", code="DRAW", is_active=False
        )

        make = User.objects.create_staff_user
        cls.ramesh = make(school=s, role=Role.SUBJECT_TEACHER, short_username="ramesh", password=PASSWORD, first_name="Ramesh", last_name="Bhati")
        cls.sunita = make(school=s, role=Role.SUBJECT_TEACHER, short_username="sunita", password=PASSWORD, first_name="Sunita", last_name="Sharma")
        cls.class_teacher = make(school=s, role=Role.CLASS_TEACHER, short_username="ct7a", password=PASSWORD)
        cls.principal = make(school=s, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD)
        cls.accountant = make(school=s, role=Role.ACCOUNTANT, short_username="acc", password=PASSWORD)
        cls.parent = make(school=s, role=Role.PARENT, short_username="p1", password=PASSWORD)

        # One paper, so a teacher can go on to enter marks after choosing the class.
        scale = GradeScale.objects.create(school=s, name="G")
        scheme = ExamScheme.objects.create(school=s, name="S", academic_year=cls.year, grade_scale=scale)
        scheme.class_levels.add(cls.level7)
        term = Term.objects.create(school=s, exam_scheme=scheme, name="Term 1", weight_percent=100)
        component = AssessmentComponent.objects.create(school=s, term=term, name="HY", code="HY", max_marks=80)
        cls.exam = Exam.objects.create(
            school=s, academic_year=cls.year, component=component, section=cls.sec7a, subject=cls.maths7
        )
        student = Student.objects.create(school=s, admission_number="A-1", first_name="Kid")
        cls.enrolment = Enrolment.objects.create(
            school=s, student=student, academic_year=cls.year, section=cls.sec7a, roll_number=1
        )

    def claim(self, user, section, subject):
        self.client.force_authenticate(user)
        return self.client.post(URL, {"section": section.pk, "subject": subject.pk}, format="json")

    def subject_row(self, user, section, subject):
        self.client.force_authenticate(user)
        data = self.client.get(URL).json()
        sec = next(r for r in data["sections"] if r["id"] == section.pk)
        return next(r for r in sec["subjects"] if r["id"] == subject.pk)

    # --- choosing a class ------------------------------------------------------

    def test_teacher_chooses_a_class_and_then_owns_its_papers(self):
        response = self.claim(self.ramesh, self.sec7a, self.maths7)
        self.assertEqual(response.status_code, 201, response.json())
        assignment = TeacherAssignment.objects.get()
        self.assertEqual((assignment.teacher, assignment.section, assignment.subject, assignment.academic_year),
                         (self.ramesh, self.sec7a, self.maths7, self.year))

        # It shows up in "my subjects" and the teacher may now enter marks for it.
        mine = self.client.get("/api/exams/", {"term": self.exam.component.term_id, "mine": "1"}).json()["results"]
        self.assertEqual([e["id"] for e in mine], [self.exam.pk])
        self.assertTrue(mine[0]["can_edit"])
        saved = self.client.post(
            f"/api/exams/{self.exam.pk}/record/",
            {"enrolment": self.enrolment.pk, "presence": "present", "marks": "55"},
            format="json",
        )
        self.assertEqual(saved.status_code, 200, saved.content)

    def test_second_teacher_picking_the_same_class_is_told_it_is_taken(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        response = self.claim(self.sunita, self.sec7a, self.maths7)
        self.assertEqual(response.status_code, 409)
        self.assertIn("already taken by Ramesh Bhati", response.json()["detail"])
        self.assertEqual(TeacherAssignment.objects.count(), 1)
        self.assertEqual(TeacherAssignment.objects.get().teacher, self.ramesh)

    def test_choosing_the_same_class_twice_is_refused_politely(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        response = self.claim(self.ramesh, self.sec7a, self.maths7)
        self.assertEqual(response.status_code, 409)
        self.assertIn("You already teach", response.json()["detail"])
        self.assertEqual(TeacherAssignment.objects.count(), 1)

    def test_one_teacher_may_take_many_classes_and_other_subjects_stay_free(self):
        for section in (self.sec7a, self.sec7b):
            self.assertEqual(self.claim(self.ramesh, section, self.maths7).status_code, 201)
        # English in 7-A is untouched by Maths being taken.
        self.assertEqual(self.claim(self.sunita, self.sec7a, self.english7).status_code, 201)
        self.assertEqual(TeacherAssignment.objects.count(), 3)

    def test_losing_a_simultaneous_race_gets_the_same_taken_message(self):
        # The pre-check sees nothing (as if both teachers pressed the button at
        # once); the database rule is what stops the second one.
        self.claim(self.ramesh, self.sec7a, self.maths7)
        with mock.patch.object(QuerySet, "exists", return_value=False):
            response = self.claim(self.sunita, self.sec7a, self.maths7)
        self.assertEqual(response.status_code, 409)
        self.assertIn("already taken by Ramesh Bhati", response.json()["detail"])
        self.assertEqual(TeacherAssignment.objects.count(), 1)

    def test_a_subject_must_belong_to_the_sections_class(self):
        response = self.claim(self.ramesh, self.sec7a, self.science8)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TeacherAssignment.objects.exists())

    def test_retired_and_unknown_subjects_cannot_be_chosen(self):
        self.assertEqual(self.claim(self.ramesh, self.sec7a, self.retired7).status_code, 404)
        self.client.force_authenticate(self.ramesh)
        self.assertEqual(self.client.post(URL, {"section": 9999, "subject": self.maths7.pk}, format="json").status_code, 404)
        self.assertEqual(self.client.post(URL, {"section": self.sec7a.pk}, format="json").status_code, 400)

    def test_class_teacher_may_also_choose_a_subject(self):
        self.assertEqual(self.claim(self.class_teacher, self.sec7a, self.english7).status_code, 201)

    def test_choosing_is_audited(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        entry = AuditLog.objects.get(action=AuditLog.Action.CLASS_CLAIMED)
        self.assertEqual(entry.actor, self.ramesh)
        self.assertIn("Maths", entry.summary)

    # --- who may use it --------------------------------------------------------

    def test_only_teachers_choose(self):
        for user in (self.principal, self.accountant, self.parent):
            self.assertEqual(self.claim(user, self.sec7a, self.maths7).status_code, 403, user.role)
        self.assertFalse(TeacherAssignment.objects.exists())

    def test_parents_and_accountants_cannot_even_look(self):
        for user in (self.parent, self.accountant):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(URL).status_code, 403, user.role)

    def test_anonymous_is_refused(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_another_schools_classes_are_invisible_and_unchoosable(self):
        other = School.objects.create(name="Beta", code="beta")
        AcademicYear.objects.create(
            school=other, name="2026-27", start_date="2026-04-01", end_date="2027-03-31", is_current=True
        )
        level = ClassLevel.objects.create(school=other, number=7)
        other_section = Section.objects.create(school=other, class_level=level, name="Z")
        other_subject = Subject.objects.create(school=other, class_level=level, name="Maths", code="MATH")
        self.assertEqual(self.claim(self.ramesh, other_section, other_subject).status_code, 404)
        self.assertEqual(self.claim(self.ramesh, self.sec7a, other_subject).status_code, 404)
        self.client.force_authenticate(self.ramesh)
        labels = {r["label"] for r in self.client.get(URL).json()["sections"]}
        self.assertNotIn(str(other_section), labels)

    def test_no_current_year_is_reported_not_crashed(self):
        AcademicYear.objects.update(is_current=False)
        self.assertEqual(self.claim(self.ramesh, self.sec7a, self.maths7).status_code, 409)
        self.assertEqual(self.client.get(URL).status_code, 409)

    # --- what the picker shows -------------------------------------------------

    def test_picker_shows_who_teaches_what_and_what_is_yours(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        row = self.subject_row(self.sunita, self.sec7a, self.maths7)
        self.assertEqual((row["teacher"], row["mine"], row["can_release"]), ("Ramesh Bhati", False, False))
        row = self.subject_row(self.ramesh, self.sec7a, self.maths7)
        self.assertEqual((row["mine"], row["can_release"]), (True, True))
        free = self.subject_row(self.sunita, self.sec7a, self.english7)
        self.assertIsNone(free["teacher"])
        self.assertIsNone(free["assignment_id"])

    def test_picker_lists_only_subjects_of_each_sections_class(self):
        self.client.force_authenticate(self.ramesh)
        data = self.client.get(URL).json()
        by_label = {r["label"]: {s["name"] for s in r["subjects"]} for r in data["sections"]}
        self.assertEqual(by_label[str(self.sec7a)], {"Maths", "English"})
        self.assertEqual(by_label[str(self.sec8a)], {"Science"})
        self.assertTrue(data["can_choose"])
        self.client.force_authenticate(self.principal)
        self.assertFalse(self.client.get(URL).json()["can_choose"])

    # --- undoing a choice ------------------------------------------------------

    def release(self, user, assignment_id):
        self.client.force_authenticate(user)
        return self.client.delete(f"{URL}{assignment_id}/")

    def test_teacher_can_undo_a_mistaken_pick_before_any_marks_exist(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        assignment = TeacherAssignment.objects.get()
        self.assertEqual(self.release(self.ramesh, assignment.pk).status_code, 204)
        self.assertFalse(TeacherAssignment.objects.exists())
        # ... and the class is free for the right teacher.
        self.assertEqual(self.claim(self.sunita, self.sec7a, self.maths7).status_code, 201)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.CLASS_RELEASED).exists())

    def test_teacher_cannot_undo_once_marks_are_entered(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        self.client.post(
            f"/api/exams/{self.exam.pk}/record/",
            {"enrolment": self.enrolment.pk, "presence": "present", "marks": "55"},
            format="json",
        )
        assignment = TeacherAssignment.objects.get()
        response = self.release(self.ramesh, assignment.pk)
        self.assertEqual(response.status_code, 409)
        self.assertIn("only the principal", response.json()["detail"])
        self.assertTrue(TeacherAssignment.objects.exists())
        self.assertFalse(self.subject_row(self.ramesh, self.sec7a, self.maths7)["can_release"])

    def test_teacher_cannot_release_someone_elses_class(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        response = self.release(self.sunita, TeacherAssignment.objects.get().pk)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(TeacherAssignment.objects.exists())

    def test_principal_can_release_any_class_even_with_marks(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        self.client.post(
            f"/api/exams/{self.exam.pk}/record/",
            {"enrolment": self.enrolment.pk, "presence": "present", "marks": "55"},
            format="json",
        )
        self.assertTrue(self.subject_row(self.principal, self.sec7a, self.maths7)["can_release"])
        self.assertEqual(self.release(self.principal, TeacherAssignment.objects.get().pk).status_code, 204)

    def test_releasing_an_unknown_assignment_is_404(self):
        self.assertEqual(self.release(self.ramesh, 9999).status_code, 404)

    def test_other_roles_cannot_release(self):
        self.claim(self.ramesh, self.sec7a, self.maths7)
        pk = TeacherAssignment.objects.get().pk
        for user in (self.accountant, self.parent):
            self.assertEqual(self.release(user, pk).status_code, 403, user.role)
        self.assertTrue(TeacherAssignment.objects.exists())
