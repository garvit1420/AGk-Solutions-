"""Creating parent logins from the guardian details already on each student.

A guardian's mobile number identifies them: students sharing a number (siblings)
share one login. Each new login gets a random temporary password, shown once to
the person who created it, and must be changed at first sign-in.
"""

import secrets
from collections import defaultdict

from django.contrib.auth import get_user_model

from apps.accounts.constants import Role

from .models import GuardianLink, Student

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
