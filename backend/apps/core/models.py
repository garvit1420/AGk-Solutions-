"""Shared model building blocks, including the multi-tenancy primitives.

Tenancy strategy: one database, one schema, and a ``school`` foreign key on
every tenant-owned row. Isolation is enforced by always filtering through
:class:`TenantQuerySet`, which fails closed when no school is in context.
"""

from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantQuerySet(models.QuerySet):
    """Queryset for rows owned by a single school."""

    def for_school(self, school):
        # Returning an empty queryset for a missing school is deliberate: a bug
        # that loses the school context must leak nothing rather than
        # everything. Never relax this into `return self`.
        if school is None:
            return self.none()
        return self.filter(school=school)

    def for_request(self, request):
        return self.for_school(getattr(request, "school", None))


class TenantModel(TimeStampedModel):
    """Base class for every model whose rows belong to one school."""

    school = models.ForeignKey(
        "schools.School",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantQuerySet.as_manager()

    class Meta:
        abstract = True
