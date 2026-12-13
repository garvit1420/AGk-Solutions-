"""Who teaches what: the principal's view of the teaching assignments.

A ``TeacherAssignment`` gives one teacher a (section, subject) pair, for example
"Maths in 7-C". Each pair can have only one teacher.
"""

from collections import defaultdict

from django.db import transaction

from apps.audit.models import AuditLog
from apps.exams.models import ExamAttendance, MarkEntry
from apps.schools.models import AcademicYear, Section

from .models import Subject, TeacherAssignment

class TeachingError(Exception):
    """A refusal the API reports as ``{"detail": message}`` with ``status``."""

    status = 400


class NoCurrentYear(TeachingError):
    status = 409


class NotFound(TeachingError):
    status = 404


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


def overview(school):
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

    rows = []
    for section in sections:
        subject_rows = []
        for subject in subjects_by_level.get(section.class_level_id, []):
            assignment = assignments.get((section.id, subject.id))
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
                    "has_marks": locked,
                    "can_release": assignment is not None,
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
        "sections": rows,
    }


def release(school, user, assignment_id):
    """Takes a class off a teacher so it can be given to someone else."""
    year = current_year(school)
    assignment = (
        TeacherAssignment.objects.select_related("teacher", "section__class_level", "subject")
        .filter(school=school, academic_year=year, pk=assignment_id)
        .first()
    )
    if assignment is None:
        raise NotFound("That teaching assignment does not exist.")
    label = _label(assignment.section, assignment.subject)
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
