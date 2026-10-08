"""Serializer base classes shared by every app's API."""

from django.core.exceptions import FieldDoesNotExist
from rest_framework import serializers
from rest_framework.relations import ManyRelatedField, PrimaryKeyRelatedField

from apps.core.tenancy import school_of


class TenantScopedSerializer(serializers.ModelSerializer):
    """A ModelSerializer whose related fields only accept the user's own school.

    By default DRF validates a foreign-key value against *every* row of the
    target table. Scoping the viewset's queryset protects reads, but not this:
    without it, a client could create an enrolment that points at another
    school's student simply by submitting that student's id. This class
    narrows each writable relation to rows owned by the requesting school, so a
    foreign id is rejected as "does not exist".
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        school = school_of(request) if request is not None else None
        for field in self.fields.values():
            self._scope_relation(field, school)

    @staticmethod
    def _scope_relation(field, school):
        relation = field.child_relation if isinstance(field, ManyRelatedField) else field
        if not isinstance(relation, PrimaryKeyRelatedField) or relation.read_only:
            return
        if relation.queryset is None:
            return

        try:
            relation.queryset.model._meta.get_field("school")
        except FieldDoesNotExist:
            return

        # Fails closed: with no school in context, nothing is selectable.
        if school is None:
            relation.queryset = relation.queryset.none()
        else:
            relation.queryset = relation.queryset.filter(school=school)
