"""Single-college helpers.

The college model runs one institution, kept as the one ``School`` row so every
existing tenant filter still applies. Platform superusers have no school of
their own, so the settings screens act on this one.
"""

from django.conf import settings


def current_college():
    from apps.schools.models import School

    code = getattr(settings, "COLLEGE_SCHOOL_CODE", "")
    schools = School.objects.filter(is_active=True)
    if code:
        return schools.filter(code=code).first()
    return schools.order_by("id").first()
