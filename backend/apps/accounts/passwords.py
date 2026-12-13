"""Passwords the system makes up, and the only way a student's can change.

A student cannot change their own password (parents share the login), so an
admin resets it here. The new password is returned once and only its hash stored.
"""

import secrets

from apps.audit.models import AuditLog

from .constants import Role
from .lockout import clear

# No 0/O, 1/l/I: these get read off a printed sheet.
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def random_password(length=10):
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def reset_student_password(user, actor=None):
    if user.role != Role.STUDENT:
        raise ValueError(f"{user.username} is not a student account.")
    password = random_password()
    user.set_password(password)  # also ends every open session
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    clear(user.username)
    if user.school_id:
        AuditLog.objects.create(
            school=user.school,
            actor=actor,
            action=AuditLog.Action.PASSWORD_RESET,
            summary=f"Password reset for {user.username}",
            target_model="accounts.User",
            target_id=str(user.pk),
        )
    return password
