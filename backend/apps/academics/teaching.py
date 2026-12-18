"""Who teaches what: the principal's view of the teaching assignments.

A ``TeacherAssignment`` gives one teacher a (section, subject) pair, for example
"Maths in 7-C". Each pair can have only one teacher.
"""

from collections import defaultdict

from django.db import transaction

from apps.audit.models import AuditLog
from apps.exams.models import ExamAttendance, MarkEntry
from apps.schools.models import AcademicYear, Department, Enrolment, Section, Teacher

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


def _departments_of_sections(school):
    """Which branch each section belongs to, read from the students in it.

    Any year counts: an earlier semester's section has no students this year.
    """
    pairs = (
        Enrolment.objects.filter(school=school, student__department__isnull=False)
        .values_list("section_id", "student__department_id")
        .distinct()
    )
    found = defaultdict(set)
    for section_id, department_id in pairs:
        found[section_id].add(department_id)
    return found


def subjects_of_section(school, section, subjects):
    """Those of the semester's ``subjects`` that this section's branch studies."""
    departments = _departments_of_sections(school).get(section.id)
    return [s for s in subjects if _belongs(s, departments)]


def branches(school):
    """The branches that have sections, each with the ids of its sections."""
    by_department = defaultdict(list)
    for section_id, department_ids in _departments_of_sections(school).items():
        for department_id in department_ids:
            by_department[department_id].append(section_id)
    return [
        {"id": d.pk, "code": d.code, "name": d.name, "section_ids": sorted(by_department[d.pk])}
        for d in Department.objects.filter(school=school, pk__in=by_department).order_by("code")
    ]


def branch_section_ids(school, department_id):
    return next((b["section_ids"] for b in branches(school) if b["id"] == department_id), [])


def _belongs(subject, departments):
    """A branch's section takes its own subjects and the ones common to every branch."""
    return not departments or subject.department_id is None or subject.department_id in departments


def overview(school, term=None):
    """Every section with its subjects and who teaches each one.

    With a term, only the sections that sit exams in it, for that term's year.
    """
    year = term.exam_scheme.academic_year if term else current_year(school)
    sections = list(
        Section.objects.filter(school=school)
        .select_related("class_level")
        .order_by("class_level__number", "name")
    )
    if term:
        sitting = set(Section.objects.filter(exams__component__term=term).values_list("pk", flat=True))
        sections = [s for s in sections if s.pk in sitting]
    subjects_by_level = defaultdict(list)
    for subject in Subject.objects.filter(school=school, is_active=True).order_by("display_order", "name"):
        subjects_by_level[subject.class_level_id].append(subject)
    assignments = {
        (a.section_id, a.subject_id): a
        for a in TeacherAssignment.objects.filter(school=school, academic_year=year).select_related("teacher")
    }
    touched = _paper_pairs_with_data(school, year)
    departments = _departments_of_sections(school)

    rows = []
    for section in sections:
        subject_rows = []
        for subject in subjects_by_level.get(section.class_level_id, []):
            if not _belongs(subject, departments.get(section.id)):
                continue
            assignment = assignments.get((section.id, subject.id))
            locked = (section.id, subject.id) in touched
            subject_rows.append(
                {
                    "id": subject.id,
                    "name": subject.name,
                    "code": subject.code,
                    "department_id": subject.department_id,
                    "teacher_id": assignment.teacher_id if assignment else None,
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
        "teachers": [
            {
                "id": t.user_id,
                "name": t.user.get_full_name() or t.user.username,
                "department_id": t.department_id,
            }
            for t in Teacher.objects.filter(school=school, user__is_active=True)
            .select_related("user")
            .order_by("user__first_name", "user__last_name")
        ],
    }


def assign(school, user, section_id, subject_id, teacher_id, term=None):
    """Gives a (section, subject) pair to a teacher, replacing whoever had it."""
    year = term.exam_scheme.academic_year if term else current_year(school)
    section = Section.objects.select_related("class_level").filter(school=school, pk=section_id).first()
    subject = Subject.objects.filter(school=school, pk=subject_id, is_active=True).first()
    teacher = (
        Teacher.objects.select_related("user")
        .filter(school=school, user_id=teacher_id, user__is_active=True)
        .first()
    )
    if section is None or subject is None or teacher is None:
        raise NotFound("That section, subject or teacher does not exist.")
    departments = _departments_of_sections(school).get(section.id)
    if subject.class_level_id != section.class_level_id or not _belongs(subject, departments):
        raise TeachingError(f"{subject.name} is not taught in {section}.")
    if subject.department_id is not None and teacher.department_id != subject.department_id:
        raise TeachingError("Choose a teacher from the same branch as the subject.")

    with transaction.atomic():
        assignment, _ = TeacherAssignment.objects.update_or_create(
            school=school, academic_year=year, section=section, subject=subject,
            defaults={"teacher": teacher.user},
        )
        AuditLog.objects.create(
            school=school,
            actor=user,
            action=AuditLog.Action.CLASS_CLAIMED,
            summary=f"{user.username} gave {_label(section, subject)} to {teacher.user.username}",
            target_model="academics.TeacherAssignment",
            target_id=str(assignment.pk),
            after={"section": section.pk, "subject": subject.pk, "teacher": teacher.user_id},
        )
    return assignment


def release(school, user, assignment_id):
    """Takes a class off a teacher so it can be given to someone else."""
    assignment = (
        TeacherAssignment.objects.select_related("teacher", "section__class_level", "subject")
        .filter(school=school, pk=assignment_id)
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
