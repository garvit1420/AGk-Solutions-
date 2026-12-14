"""The principal's view of who teaches what."""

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
from apps.audit.models import AuditLog
from apps.exams.models import Exam
from apps.schools.models import (
    AcademicYear,
    ClassLevel,
    Department,
    Enrolment,
    School,
    Section,
    Student,
    Teacher,
)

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
        cls.ramesh = make(school=s, role=Role.TEACHER, short_username="ramesh", password=PASSWORD, first_name="Ramesh", last_name="Bhati")
        cls.principal = make(school=s, role=Role.PRINCIPAL, short_username="principal", password=PASSWORD)
        cls.student_user = make(school=s, role=Role.STUDENT, short_username="s1", password=PASSWORD)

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

    def assign(self, section, subject, teacher=None):
        return TeacherAssignment.objects.create(
            school=self.school, academic_year=self.year, teacher=teacher or self.ramesh, section=section, subject=subject
        )

    def subject_row(self, section, subject):
        self.client.force_authenticate(self.principal)
        data = self.client.get(URL).json()
        sec = next(r for r in data["sections"] if r["id"] == section.pk)
        return next(r for r in sec["subjects"] if r["id"] == subject.pk)

    def release(self, user, assignment_id):
        self.client.force_authenticate(user)
        return self.client.delete(f"{URL}{assignment_id}/")

    def test_shows_who_teaches_what(self):
        self.assign(self.sec7a, self.maths7)
        row = self.subject_row(self.sec7a, self.maths7)
        self.assertEqual((row["teacher"], row["can_release"]), ("Ramesh Bhati", True))
        free = self.subject_row(self.sec7a, self.english7)
        self.assertIsNone(free["teacher"])
        self.assertIsNone(free["assignment_id"])

    def test_lists_only_subjects_of_each_sections_class(self):
        self.client.force_authenticate(self.principal)
        data = self.client.get(URL).json()
        by_label = {r["label"]: {s["name"] for s in r["subjects"]} for r in data["sections"]}
        self.assertEqual(by_label[str(self.sec7a)], {"Maths", "English"})
        self.assertEqual(by_label[str(self.sec8a)], {"Science"})

    def test_principal_can_release_any_class_even_with_marks(self):
        assignment = self.assign(self.sec7a, self.maths7)
        self.client.force_authenticate(self.principal)
        saved = self.client.post(
            f"/api/exams/{self.exam.pk}/record/",
            {"enrolment": self.enrolment.pk, "presence": "present", "marks": "55"},
            format="json",
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertTrue(self.subject_row(self.sec7a, self.maths7)["has_marks"])
        self.assertEqual(self.release(self.principal, assignment.pk).status_code, 204)
        self.assertFalse(TeacherAssignment.objects.exists())
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.CLASS_RELEASED).exists())

    def test_releasing_an_unknown_assignment_is_404(self):
        self.assertEqual(self.release(self.principal, 9999).status_code, 404)

    def test_only_the_principal_may_look_or_release(self):
        assignment = self.assign(self.sec7a, self.maths7)
        for user in (self.ramesh, self.student_user):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(URL).status_code, 403, user.role)
            self.assertEqual(self.release(user, assignment.pk).status_code, 403, user.role)
        self.assertTrue(TeacherAssignment.objects.exists())

    def test_principal_assigns_and_changes_the_teacher(self):
        cse = Department.objects.create(school=self.school, code="CSE", name="Computer Science")
        other = User.objects.create_staff_user(school=self.school, role=Role.TEACHER, short_username="s2", password=PASSWORD)
        for number, user in enumerate((self.ramesh, other), start=1):
            Teacher.objects.create(school=self.school, user=user, department=cse, employee_no=f"E{number}")
        self.client.force_authenticate(self.principal)
        for user in (self.ramesh, other):
            body = {"section": self.sec7a.pk, "subject": self.maths7.pk, "teacher": user.pk}
            self.assertEqual(self.client.post(URL, body, format="json").status_code, 204)
            self.assertEqual(TeacherAssignment.objects.get().teacher, user)
        self.client.force_authenticate(self.ramesh)
        self.assertEqual(self.client.post(URL, body, format="json").status_code, 403)

    def test_a_branch_section_lists_only_its_own_subjects(self):
        cse = Department.objects.create(school=self.school, code="CSE", name="Computer Science")
        ece = Department.objects.create(school=self.school, code="ECE", name="Electronics")
        Student.objects.update(department=cse)
        Subject.objects.filter(pk=self.english7.pk).update(department=ece)
        # The students' enrolment is from an earlier year than the current one.
        earlier = AcademicYear.objects.create(
            school=self.school, name="2025-26", start_date="2025-04-01", end_date="2026-03-31"
        )
        Enrolment.objects.update(academic_year=earlier)
        self.client.force_authenticate(self.principal)
        rows = self.client.get(URL).json()["sections"]
        names = {s["name"] for r in rows if r["id"] == self.sec7a.pk for s in r["subjects"]}
        self.assertEqual(names, {"Maths"})

    def test_a_term_shows_only_the_sections_that_sit_its_exams(self):
        self.client.force_authenticate(self.principal)
        term = self.exam.component.term_id
        rows = self.client.get(URL, {"term": term}).json()["sections"]
        self.assertEqual([r["id"] for r in rows], [self.sec7a.pk])
        listed = self.client.get("/api/sections/", {"term": term}).json()["results"]
        self.assertEqual([r["id"] for r in listed], [self.sec7a.pk])

    def test_anonymous_is_refused(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(URL).status_code, (401, 403))

    def test_another_schools_classes_are_invisible(self):
        other = School.objects.create(name="Beta", code="beta")
        level = ClassLevel.objects.create(school=other, number=7)
        other_section = Section.objects.create(school=other, class_level=level, name="Z")
        self.client.force_authenticate(self.principal)
        labels = {r["label"] for r in self.client.get(URL).json()["sections"]}
        self.assertNotIn(str(other_section), labels)

    def test_no_current_year_is_reported_not_crashed(self):
        AcademicYear.objects.update(is_current=False)
        self.client.force_authenticate(self.principal)
        self.assertEqual(self.client.get(URL).status_code, 409)
