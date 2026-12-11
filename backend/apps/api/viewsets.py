"""Tenant-scoped viewset bases.

Every API viewset that serves school data should extend
:class:`TenantScopedViewSet`. It narrows the queryset to the requesting user's
school and stamps that school onto anything created, so neither a guessed
primary key nor a tampered request body can cross the tenant boundary.
"""

from rest_framework import viewsets

from apps.core.tenancy import school_of

from .permissions import CanConfigureSchool, IsSchoolStaff


class TenantScopedViewSet(viewsets.ModelViewSet):
    # School staff only. Parents also belong to a school, but must never be able
    # to list its students, enrolments or guardians' contact details.
    permission_classes = [IsSchoolStaff]

    # No DELETE by default. Removing a year, class, subject or student cascades
    # into exams and marks and would silently erase academic history; records
    # are deactivated instead. A viewset whose rows are safe to delete must
    # opt in by adding "delete" back.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_queryset(self):
        # Narrowing here also scopes detail routes, because DRF's object lookup
        # filters this same queryset. A row belonging to another school returns
        # 404 rather than leaking its existence.
        return super().get_queryset().for_school(school_of(self.request))

    def perform_create(self, serializer):
        # The school comes from the authenticated user, never from the payload,
        # so a client cannot create rows under a different school.
        serializer.save(school=school_of(self.request))


class ConfigurableResourceViewSet(TenantScopedViewSet):
    """Readable by any school user; writable only by admins and the principal."""

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsSchoolStaff()]
        return [CanConfigureSchool()]


class TenantReadOnlyViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsSchoolStaff]

    def get_queryset(self):
        return super().get_queryset().for_school(school_of(self.request))
