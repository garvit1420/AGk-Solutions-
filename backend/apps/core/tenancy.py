def school_of(request):
    """Returns the active school for a request, derived only from its user.

    This is the single source of truth for tenancy. It reads the authenticated
    user at call time, so it works the same in Django views (after
    AuthenticationMiddleware) and in DRF views (after DRF's own
    authentication), without depending on middleware ordering.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return None
    return user.school
