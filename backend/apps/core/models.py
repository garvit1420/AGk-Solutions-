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
        verbose_name="college",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantQuerySet.as_manager()

    class Meta:
        abstract = True


class SchoolSetting(models.Model):
    """One overridden value from :mod:`apps.core.settings_registry`.

    A key with no row uses the registry default, so a fresh install behaves
    exactly like the old hard-coded constants.
    """

    school = models.ForeignKey(
        "schools.School", on_delete=models.CASCADE, related_name="settings_values"
    )
    key = models.CharField(max_length=80)
    value = models.JSONField()
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]
        constraints = [
            models.UniqueConstraint(fields=["school", "key"], name="unique_setting_per_school")
        ]

    def __str__(self):
        return f"{self.key}={self.value!r}"
