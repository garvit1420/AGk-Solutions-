"""Teachers choose the classes they teach.

A teacher picks a (section, subject) pair, for example "Maths in 7-C". Each
pair can have only one teacher, so a second teacher who picks the same one is
told it is already taken. The picks are ``TeacherAssignment`` rows, the same
rows mark entry is checked against, so choosing a class here is what lets the
teacher upload that paper's marks.

The one-teacher-per-pair rule lives in the database (``one_teacher_per_subject_per_section``),
so two teachers pressing the button at the same moment cannot both win.
"""

from collections import defaultdict

from django.db import IntegrityError, transaction

from apps.accounts.constants import Role
from apps.audit.models import AuditLog
from apps.exams.models import ExamAttendance, MarkEntry
from apps.schools.models import AcademicYear, Section

from .models import Subject, TeacherAssignment

TEACHER_ROLES = (Role.SUBJECT_TEACHER, Role.CLASS_TEACHER)
RELEASE_ANY_ROLES = (Role.ADMIN, Role.PRINCIPAL)


class TeachingError(Exception):
    """A refusal the API reports as ``{"detail": message}`` with ``status``."""

    status = 400


class NoCurrentYear(TeachingError):
    status = 409


class NotFound(TeachingError):
    status = 404


class Forbidden(TeachingError):
    status = 403


class AlreadyTaken(TeachingError):
    status = 409


class CannotRelease(TeachingError):
    status = 409


def current_year(school):
    year = AcademicYear.objects.filter(school=school, is_current=True).first()
    if year is None:
        raise NoCurrentYear("There is no current academic year yet. Ask the principal to set one.")
    return year


def _label(section, subject):
    return f"{subject.name} in {section}"


def _paper_pairs_with_data(school, year):
    """(section, subject) pairs that already have attendance or marks recorded."""
    pairs = set()
    for model in (MarkEntry, ExamAttendance):
        pairs.update(
            model.objects.filter(school=school, exam__academic_year=year)
            .values_list("exam__section_id", "exam__subject_id")
            .distinct()
        )
    return pairs


def overview(school, user):
    """Every section with its subjects and who teaches each one."""
    year = current_year(school)
    sections = list(
        Section.objects.filter(school=school)
        .select_related("class_level")
        .order_by("class_level__number", "name")
    )
    subjects_by_level = defaultdict(list)
    for subject in Subject.objects.filter(school=school, is_active=True).order_by("display_order", "name"):
        subjects_by_level[subject.class_level_id].append(subject)
    assignments = {
        (a.section_id, a.subject_id): a
        for a in TeacherAssignment.objects.filter(school=school, academic_year=year).select_related("teacher")
    }
    touched = _paper_pairs_with_data(school, year)
    is_admin = user.role in RELEASE_ANY_ROLES

    rows = []
    for section in sections:
        subject_rows = []
        for subject in subjects_by_level.get(section.class_level_id, []):
            assignment = assignments.get((section.id, subject.id))
            mine = assignment is not None and assignment.teacher_id == user.id
            locked = (section.id, subject.id) in touched
            subject_rows.append(
                {
                    "id": subject.id,
                    "name": subject.name,
                    "code": subject.code,
                    "assignment_id": assignment.id if assignment else None,
                    "teacher": (assignment.teacher.get_full_name() or assignment.teacher.username)
                    if assignment
                    else None,
                    "mine": mine,
                    "has_marks": locked,
                    "can_release": assignment is not None and (is_admin or (mine and not locked)),
                }
            )
        rows.append(
            {
                "id": section.id,
                "label": str(section),
                "class_number": section.class_level.number,
                "subjects": subject_rows,
            }
        )
    return {
        "academic_year": year.name,
        "can_choose": user.role in TEACHER_ROLES,
        "sections": rows,
    }


def claim(school, user, section_id, subject_id):
    """Gives ``user`` the (section, subject) pair, or says who already has it."""
    if user.role not in TEACHER_ROLES:
        raise Forbidden("Only teachers choose the sections they teach.")
    year = current_year(school)
    section = Section.objects.select_related("class_level").filter(school=school, pk=section_id).first()
    subject = Subject.objects.filter(school=school, pk=subject_id, is_active=True).first()
    if section is None or subject is None:
        raise NotFound("That section or subject does not exist.")
    if subject.class_level_id != section.class_level_id:
        raise TeachingError(f"{subject.name} is not taught in {section}.")

    def taken_message():
        holder = (
            TeacherAssignment.objects.select_related("teacher")
            .filter(school=school, academic_year=year, section=section, subject=subject)
            .first()
        )
        if holder is not None and holder.teacher_id == user.id:
            return f"You already teach {_label(section, subject)}."
        name = (holder.teacher.get_full_name() or holder.teacher.username) if holder else "another teacher"
        return f"{_label(section, subject)} is already taken by {name}."

    with transaction.atomic():
        if TeacherAssignment.objects.filter(
            school=school, academic_year=year, section=section, subject=subject
        ).exists():
            raise AlreadyTaken(taken_message())
        try:
            # A savepoint, so losing a race does not poison the outer transaction.
            with transaction.atomic():
                assignment = TeacherAssignment.objects.create(
                    school=school, academic_year=year, teacher=user, section=section, subject=subject
                )
        except IntegrityError:
            raise AlreadyTaken(taken_message()) from None
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.CLASS_CLAIMED,
            summary=f"{user.username} chose to teach {_label(section, subject)}",
            target_model="academics.TeacherAssignment",
            target_id=str(assignment.pk),
            after={"section": section.pk, "subject": subject.pk},
        )
    return assignment


def release(school, user, assignment_id):
    """Takes a class off a teacher so someone else can pick it.

    The principal and admins may always do this. A teacher may only undo their
    own pick, and only while no attendance or marks exist for that class, so
    entered marks never end up with nobody responsible for them.
    """
    year = current_year(school)
    assignment = (
        TeacherAssignment.objects.select_related("teacher", "section__class_level", "subject")
        .filter(school=school, academic_year=year, pk=assignment_id)
        .first()
    )
    if assignment is None:
        raise NotFound("That teaching assignment does not exist.")
    label = _label(assignment.section, assignment.subject)
    if user.role not in RELEASE_ANY_ROLES:
        if assignment.teacher_id != user.id:
            owner = assignment.teacher.get_full_name() or assignment.teacher.username
            raise Forbidden(f"{label} belongs to {owner}. You can only undo your own choice.")
        if (assignment.section_id, assignment.subject_id) in _paper_pairs_with_data(school, year):
            raise CannotRelease(
                f"Marks are already entered for {label}, so only the principal can change it."
            )
    with transaction.atomic():
        owner_name = assignment.teacher.get_full_name() or assignment.teacher.username
        pk = assignment.pk
        assignment.delete()
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.CLASS_RELEASED,
            summary=f"{user.username} released {label} (was {owner_name})",
            target_model="academics.TeacherAssignment",
            target_id=str(pk),
        )
