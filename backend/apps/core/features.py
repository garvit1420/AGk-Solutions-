"""Switching whole endpoints off behind a feature flag.

A disabled feature answers 404, as if the endpoint did not exist, so neither
the UI nor a curious client can reach fee or attendance data.
"""

from functools import wraps

from django.http import Http404

from .settings_registry import feature_on
from .tenancy import school_of


def gated(feature, view):
    """Wraps a view so it answers 404 unless ``feature.<feature>`` is on."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not feature_on(feature, school_of(request)):
            raise Http404(f"The {feature} feature is switched off.")
        return view(request, *args, **kwargs)

    # DRF views are CSRF-exempt at the Django layer and enforce CSRF themselves.
    wrapper.csrf_exempt = getattr(view, "csrf_exempt", False)
    return wrapper
