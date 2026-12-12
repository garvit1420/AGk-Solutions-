"""Permissions for the two active roles of the college model.

``teacher`` writes marks, but only for papers whose subject and section they are
assigned to. ``student`` reads their own marks, results and statistics, and may
create and delete their own study analyses; nothing else.
"""

from rest_framework.permissions import BasePermission

from .constants import Role


def teacher_of(user):
    """The Teacher row for ``user``, or None."""
    if not getattr(user, "is_authenticated", False) or user.role != Role.TEACHER:
        return None
    from apps.schools.models import Teacher

    return Teacher.objects.select_related("department").filter(user=user, school_id=user.school_id).first()


def student_of(user):
    """The Student row linked to ``user``, or None."""
    if not getattr(user, "is_authenticated", False) or user.role != Role.STUDENT:
        return None
    from apps.schools.models import Student

    return (
        Student.objects.select_related("department")
        .filter(user=user, school_id=user.school_id, is_active=True)
        .first()
    )


class IsTeacher(BasePermission):
    """role == teacher and a Teacher row exists. Sets ``request.teacher``."""

    message = "Only teachers can do this."

    def has_permission(self, request, view):
        teacher = teacher_of(request.user)
        if teacher is None or request.user.school_id is None:
            return False
        request.teacher = teacher
        return True


class IsStudent(BasePermission):
    """role == student and a linked Student row exists. Sets ``request.student``.

    Students may only read, except the study-analysis endpoints, which declare
    ``student_may_write = True`` on the view.
    """

    message = "Only students can do this."

    def has_permission(self, request, view):
        student = student_of(request.user)
        if student is None:
            return False
        if request.user.must_change_password:
            self.message = "Change your temporary password first."
            return False
        if request.method not in ("GET", "HEAD", "OPTIONS") and not getattr(
            view, "student_may_write", False
        ):
            self.message = "Students can only read marks and results."
            return False
        request.student = student
        return True


def can_mark_paper(user, paper):
    """Whether ``user`` is a teacher assigned to ``paper``'s subject and section."""
    from apps.academics.models import TeacherAssignment

    if teacher_of(user) is None or paper.school_id != user.school_id:
        return False
    return TeacherAssignment.objects.filter(
        school=paper.school_id,
        academic_year=paper.academic_year_id,
        teacher=user,
        subject=paper.subject_id,
        section=paper.section_id,
    ).exists()


class CanMarkPaper(IsTeacher):
    """Object-level: the paper's subject is in the teacher's teaching assignments."""

    message = "You are not assigned to this paper."

    def has_object_permission(self, request, view, obj):
        return can_mark_paper(request.user, obj)
