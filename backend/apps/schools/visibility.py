"""What a teacher may see of the school's students.

A class teacher sees the students of their own section, and a subject teacher
sees the students of the sections they teach. Both also see the sections they
are the class teacher of or teach a subject in. Principal, admin and accountant
see everyone. Parents never reach these screens at all.

Teachers get no guardian phone or email from the student list: the class
teacher's own parent-meeting sheet carries those for their section.
"""

from apps.accounts.constants import Role

from .models import Section

TEACHER_ROLES = (Role.CLASS_TEACHER, Role.SUBJECT_TEACHER)


def is_teacher(user):
    return user.role in TEACHER_ROLES


def own_class_only(school, user):
    """Section ids a class teacher is limited to on school-wide screens, else None (no limit)."""
    if user.role != Role.CLASS_TEACHER:
        return None
    return set(Section.objects.filter(school=school, class_teacher=user).values_list("pk", flat=True))


def teacher_section_ids(school, user):
    """Sections of the current year a teacher is in charge of or teaches in."""
    # Imported here because the academics app itself imports from schools.
    from apps.academics.models import TeacherAssignment

    ids = set(Section.objects.filter(school=school, class_teacher=user).values_list("pk", flat=True))
    ids |= set(
        TeacherAssignment.objects.filter(
            school=school, teacher=user, academic_year__is_current=True
        ).values_list("section_id", flat=True)
    )
    return ids
