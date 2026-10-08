import logging

from django.db import IntegrityError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.views import set_rollback

logger = logging.getLogger("apps.api")


def exception_handler(exc, context):
    """DRF's handler, plus a clean 400 for database constraint violations.

    Unique and check constraints are enforced in the database, so a duplicate
    roll number or an overlapping grade band surfaces as an IntegrityError.
    Without this it would reach the client as a 500. The underlying database
    message is logged but not returned, since it can reveal table and
    constraint names.
    """
    response = drf_exception_handler(exc, context)
    if response is not None:
        return response

    if isinstance(exc, IntegrityError):
        logger.info("Constraint violation in %s: %s", context.get("view"), exc)
        # Marks the request's transaction for rollback, as DRF does for its own
        # exceptions, so nothing half-written is committed.
        set_rollback()
        return Response(
            {"detail": "This conflicts with an existing record or violates a data rule."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return None
