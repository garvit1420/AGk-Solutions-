"""Locks a username for a while after repeated wrong passwords.

Counted per username whether or not it exists, so a locked reply says nothing
about which accounts are real.
"""

from datetime import timedelta

from django.utils import timezone

from apps.core.settings_registry import get_setting

LOCK_MINUTES = 15


def _key(username):
    return username.strip().lower()[:150]


def locked_minutes(username):
    """Whole minutes left on the lock, or 0 when the name may try again."""
    from .models import LoginThrottle

    row = LoginThrottle.objects.filter(username=_key(username)).first()
    if row is None or row.locked_until is None or row.locked_until <= timezone.now():
        return 0
    return int((row.locked_until - timezone.now()).total_seconds() // 60) + 1


def record_failure(username, school):
    from .models import LoginThrottle

    row, _ = LoginThrottle.objects.select_for_update().get_or_create(username=_key(username))
    if row.locked_until and row.locked_until <= timezone.now():
        row.failures, row.locked_until = 0, None
    row.failures += 1
    if row.failures >= get_setting(school, "auth.max_failed_logins"):
        row.locked_until = timezone.now() + timedelta(minutes=LOCK_MINUTES)
    row.save()


def clear(username):
    from .models import LoginThrottle

    LoginThrottle.objects.filter(username=_key(username)).delete()
