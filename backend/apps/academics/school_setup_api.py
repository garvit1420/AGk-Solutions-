"""API for the school setup page (see ``setup.py``). Principal and admin only."""

from decimal import Decimal

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.academics.models import AssessmentComponent
from apps.core.settings_registry import get_setting
from apps.api.permissions import CanConfigureSchool
from apps.core.tenancy import school_of

from . import school_setup as setup


def _refusal(exc):
    return Response({"detail": str(exc)}, status=exc.status)


class YearSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class SubjectsSerializer(serializers.Serializer):
    class_levels = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=12)
    subjects = serializers.ListField(
        child=serializers.CharField(max_length=100, allow_blank=True), min_length=1, max_length=100
    )


class ComponentSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    max_marks = serializers.DecimalField(
        max_digits=6, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("1000")
    )
    # Left out: worked out from the name.
    part = serializers.ChoiceField(choices=AssessmentComponent.Part.values, required=False, allow_blank=True)


class TermSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    weight_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("100")
    )
    components = ComponentSerializer(many=True, min_length=1, max_length=setup.MAX_COMPONENTS)


class SchemeSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    class_levels = serializers.ListField(child=serializers.IntegerField(min_value=1), min_length=1, max_length=12)
    passing_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal("1"), max_value=Decimal("100"), required=False
    )
    terms = TermSerializer(many=True, min_length=1, max_length=setup.MAX_TERMS)


class PapersSerializer(serializers.Serializer):
    term = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class SetupStatusView(APIView):
    permission_classes = [CanConfigureSchool]

    def get(self, request):
        return Response(setup.status(school_of(request)))


class SetupYearView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        data = YearSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            year = setup.create_year(
                school_of(request), request.user, data.validated_data["start_date"], data.validated_data["end_date"]
            )
        except setup.SetupError as exc:
            return _refusal(exc)
        return Response({"id": year.pk, "name": year.name}, status=201)


class SetupSubjectsView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        data = SubjectsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            result = setup.add_subjects(
                school_of(request), request.user, data.validated_data["class_levels"], data.validated_data["subjects"]
            )
        except setup.SetupError as exc:
            return _refusal(exc)
        return Response(result, status=201 if result["created"] else 200)


class SetupSchemeView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        data = SchemeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        try:
            scheme = setup.create_scheme(
                school_of(request),
                request.user,
                v.get("name", ""),
                v["class_levels"],
                [dict(t, components=[dict(c) for c in t["components"]]) for t in v["terms"]],
                v.get("passing_percent")
                or Decimal(str(get_setting(school_of(request), "result.passing_percentage"))),
            )
        except setup.SetupError as exc:
            return _refusal(exc)
        return Response({"id": scheme.pk, "name": scheme.name}, status=201)


class SetupPapersView(APIView):
    permission_classes = [CanConfigureSchool]

    def post(self, request):
        data = PapersSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            result = setup.create_papers(school_of(request), request.user, data.validated_data.get("term"))
        except setup.SetupError as exc:
            return _refusal(exc)
        return Response(result, status=201 if result["created"] else 200)
