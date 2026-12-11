"""Creating parent logins from the guardian details already on each student.

A guardian's mobile number identifies them: students sharing a number (siblings)
share one login. Each new login gets a random temporary password, shown once to
the person who created it, and must be changed at first sign-in.
"""

import secrets
from collections import defaultdict

from django.contrib.auth import get_user_model

from django.utils.text import slugify

from apps.accounts.constants import Role

from .models import Enrolment, GuardianLink, Student

User = get_user_model()

# Hashing a password is deliberately slow, so one request makes a bounded number
# of logins. The summary says how many are left; run it again for the rest.
MAX_LOGINS_PER_RUN = 100

# No 0/O, 1/l/I: these passwords get read off a printed sheet.
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def temporary_password():
    return "".join(secrets.choice(_ALPHABET) for _ in range(10))


def _unlinked_students(school):
    linked = GuardianLink.objects.filter(school=school).values("student_id")
    return Student.objects.filter(school=school, is_active=True).exclude(id__in=linked)


def summary(school):
    unlinked = _unlinked_students(school)
    active = Student.objects.filter(school=school, is_active=True)
    without_phone = unlinked.filter(guardian_phone="").count()
    return {
        "students": active.count(),
        "linked": active.count() - unlinked.count(),
        "waiting_for_login": unlinked.count() - without_phone,
        "no_phone": without_phone,
        "per_run": MAX_LOGINS_PER_RUN,
    }


def create_parent_logins(school):
    """Returns a list of ``{username, password, guardian, phone, children, is_new}``.

    ``password`` is ``None`` for a login that already existed: it is never
    re-issued or revealed, only given the extra children.
    """
    by_phone = defaultdict(list)
    for student in _unlinked_students(school).exclude(guardian_phone="").order_by(
        "guardian_phone", "first_name", "id"
    ):
        by_phone[student.guardian_phone].append(student)

    logins = []
    for phone, children in list(by_phone.items())[:MAX_LOGINS_PER_RUN]:
        short = f"p{phone}"
        username = f"{school.code}.{short}"
        user = User.objects.filter(username=username).first()
        password = None
        if user is None:
            password = temporary_password()
            user = User.objects.create_staff_user(
                school=school,
                role=Role.PARENT,
                short_username=short,
                password=password,
                first_name=(children[0].guardian_name or "Parent")[:150],
                phone=phone,
                must_change_password=True,
            )
        elif user.school_id != school.id or user.role != Role.PARENT:
            continue  # the username is taken by a different kind of account
        GuardianLink.objects.bulk_create(
            [GuardianLink(school=school, user=user, student=c) for c in children],
            ignore_conflicts=True,
        )
        logins.append(
            {
                "username": user.username,
                "password": password,
                "guardian": children[0].guardian_name,
                "phone": phone,
                "children": [c.full_name for c in children],
                "is_new": password is not None,
            }
        )
    return logins


# --- Student logins ---------------------------------------------------------
# A student signs in as themselves: the username is "<school>.<student name>"
# and the temporary password is their roll number in the current session. The
# password must be changed at first sign-in. The login is linked to its own
# student record with a GuardianLink, so the parent portal's checks (own
# children only) apply unchanged.


def _students_without_login(school):
    with_login = GuardianLink.objects.filter(school=school, user__role=Role.STUDENT).values(
        "student_id"
    )
    return Student.objects.filter(school=school, is_active=True).exclude(id__in=with_login)


def student_summary(school):
    active = Student.objects.filter(school=school, is_active=True)
    waiting = _students_without_login(school).count()
    return {
        "students": active.count(),
        "linked": active.count() - waiting,
        "waiting_for_login": waiting,
        "no_phone": 0,
        "per_run": MAX_LOGINS_PER_RUN,
    }


def _free_username(school, student):
    """The student's name, made unique: Aarav Sharma, then Aarav Sharma + admission no."""
    for candidate in (student.full_name, f"{student.full_name} {student.admission_number}"):
        short = slugify(candidate)
        if short and not User.objects.filter(username=f"{school.code}.{short}").exists():
            return candidate
    return None


def create_student_logins(school):
    """Returns ``{username, password, guardian, phone, children, is_new}`` rows.

    Same shape as :func:`create_parent_logins` so one table and CSV serve both.
    ``guardian`` holds the student's name and ``phone`` their roll number.
    """
    logins = []
    batch = _students_without_login(school).order_by("first_name", "last_name", "id")
    roll_of = dict(
        Enrolment.objects.filter(
            school=school, academic_year__is_current=True, status=Enrolment.Status.ACTIVE
        ).values_list("student_id", "roll_number")
    )
    for student in batch[:MAX_LOGINS_PER_RUN]:
        name = _free_username(school, student)
        if name is None:
            continue  # a name with no usable letters or digits
        roll = roll_of.get(student.id)
        # Roll number is the starting password; a student with none this
        # session gets a random one instead of an empty password.
        password = str(roll) if roll else temporary_password()
        user = User.objects.create_staff_user(
            school=school,
            role=Role.STUDENT,
            short_username=name,
            password=password,
            first_name=student.first_name[:150],
            last_name=student.last_name[:150],
            must_change_password=True,
        )
        GuardianLink.objects.get_or_create(school=school, user=user, student=student)
        logins.append(
            {
                "username": user.username,
                "password": password,
                "guardian": student.full_name,
                "phone": str(roll) if roll else "-",
                "children": [student.full_name],
                "is_new": True,
            }
        )
    return logins
