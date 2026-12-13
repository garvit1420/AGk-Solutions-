"""A tiny hand-checkable college shared by the marks, result and statistics tests.

CSE semester 3, section CSE-A, has five students and two subjects (DS, DL), each
with a Midterm (30) and an End Term (70). ECE has one section with two students.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model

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
CSE_NAMES = ["Asha", "Bina", "Chetan", "Dev", "Esha"]


def make_user(school, username, role):
    return User.objects.create_user(
        username=username, password=PASSWORD, school=school, role=role,
        first_name=username.split(".")[-1].title(),
    )


def build_college(cls):
    cls.school = school = School.objects.create(name="Test College", code="tc")
    cls.year = year = AcademicYear.objects.create(
        school=school, name="2026-27", start_date="2026-07-01", end_date="2027-06-30", is_current=True
    )
    cls.level = level = ClassLevel.objects.create(school=school, number=3, name="Semester 3")
    scale = GradeScale.objects.create(school=school, name="G")
    for grade, low, high in [("A", 75, 100), ("B", 60, 74), ("C", 33, 59), ("F", 0, 32)]:
        GradeBand.objects.create(school=school, grade_scale=scale, grade=grade, min_percent=low, max_percent=high)
    scheme = ExamScheme.objects.create(school=school, name="S", academic_year=year, grade_scale=scale)
    scheme.class_levels.add(level)
    cls.term = term = Term.objects.create(school=school, exam_scheme=scheme, name="Odd", weight_percent=100)
    cls.mid = AssessmentComponent.objects.create(
        school=school, term=term, name="Midterm", code="MID", max_marks=Decimal("30"), sequence=1
    )
    cls.end = AssessmentComponent.objects.create(
        school=school, term=term, name="End Term", code="END", max_marks=Decimal("70"), sequence=2
    )

    cls.cse = Department.objects.create(school=school, code="CSE", name="Computer Science")
    cls.ece = Department.objects.create(school=school, code="ECE", name="Electronics")
    cls.cse_a = Section.objects.create(school=school, class_level=level, name="CSE-A")
    cls.ece_a = Section.objects.create(school=school, class_level=level, name="ECE-A")

    def subject(dept, code, name):
        return Subject.objects.create(school=school, class_level=level, department=dept, code=code, name=name)

    cls.ds = subject(cls.cse, "CS1", "Data Structures")
    cls.dl = subject(cls.cse, "CS2", "Digital Logic")
    cls.nt = subject(cls.ece, "EC1", "Network Theory")

    def teacher(username, dept, pairs):
        user = make_user(school, username, Role.TEACHER)
        Teacher.objects.create(school=school, user=user, department=dept, employee_no=username)
        for section, sub in pairs:
            TeacherAssignment.objects.create(
                school=school, academic_year=year, teacher=user, section=section, subject=sub
            )
        return user

    cls.teacher = teacher("teacher.cse1", cls.cse, [(cls.cse_a, cls.ds), (cls.cse_a, cls.dl)])
    cls.ece_teacher = teacher("teacher.ece1", cls.ece, [(cls.ece_a, cls.nt)])

    def paper(section, sub, component):
        return Exam.objects.create(
            school=school, academic_year=year, component=component, section=section, subject=sub
        )

    cls.ds_mid = paper(cls.cse_a, cls.ds, cls.mid)
    cls.ds_end = paper(cls.cse_a, cls.ds, cls.end)
    cls.dl_mid = paper(cls.cse_a, cls.dl, cls.mid)
    cls.dl_end = paper(cls.cse_a, cls.dl, cls.end)
    cls.nt_mid = paper(cls.ece_a, cls.nt, cls.mid)
    cls.nt_end = paper(cls.ece_a, cls.nt, cls.end)

    def students(section, dept, names, prefix):
        rows = []
        for roll, name in enumerate(names, start=1):
            user = make_user(school, f"student.{prefix}{roll:03d}", Role.STUDENT)
            student = Student.objects.create(
                school=school, admission_number=f"{prefix}-{roll}", first_name=name, user=user,
                department=dept, semester=3,
            )
            Enrolment.objects.create(
                school=school, student=student, academic_year=year, section=section, roll_number=roll
            )
            rows.append(student)
        return rows

    cls.students = students(cls.cse_a, cls.cse, CSE_NAMES, "cse")
    cls.ece_students = students(cls.ece_a, cls.ece, ["Farid", "Gita"], "ece")


def enter(teacher, paper, students, values):
    from apps.exams.services.marks import upsert_marks

    return upsert_marks(
        teacher,
        paper,
        [{"student_id": s.pk, "marks": Decimal(str(v))} for s, v in zip(students, values)],
    )
