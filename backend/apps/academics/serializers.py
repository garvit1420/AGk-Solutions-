from rest_framework import serializers

from apps.api.serializers import TenantScopedSerializer

from .models import GradeBand, GradeScale, Subject


class SubjectSerializer(TenantScopedSerializer):
    class_name = serializers.CharField(source="class_level.name", read_only=True)

    class Meta:
        model = Subject
        fields = [
            "id",
            "name",
            "code",
            "class_level",
            "class_name",
            "kind",
            "is_optional",
            "display_order",
            "is_active",
        ]


class GradeBandSerializer(TenantScopedSerializer):
    class Meta:
        model = GradeBand
        fields = ["id", "grade", "min_percent", "max_percent", "description", "is_pass"]


class GradeScaleSerializer(TenantScopedSerializer):
    bands = GradeBandSerializer(many=True, read_only=True)

    class Meta:
        model = GradeScale
        fields = ["id", "name", "is_default", "bands"]
