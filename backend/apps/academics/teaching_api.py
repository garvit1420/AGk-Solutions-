"""API for the principal's teaching assignments page (see ``teaching.py``)."""

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import CanConfigureSchool
from apps.core.tenancy import school_of

from . import teaching
from .api import resolve_term


def _asked_term(request):
    """The term the screen is showing, if it named one."""
    named = request.query_params.get("term") or request.data.get("term")
    return resolve_term(request) if named else None


def _refusal(exc):
    return Response({"detail": str(exc)}, status=exc.status)


class AssignSerializer(serializers.Serializer):
    section = serializers.IntegerField(min_value=1)
    subject = serializers.IntegerField(min_value=1)
    teacher = serializers.IntegerField(min_value=1)


class TeachingView(APIView):
    permission_classes = [CanConfigureSchool]

    def get(self, request):
        try:
            return Response(teaching.overview(school_of(request), _asked_term(request)))
        except teaching.TeachingError as exc:
            return _refusal(exc)

    def post(self, request):
        data = AssignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            teaching.assign(
                school_of(request), request.user,
                data.validated_data["section"], data.validated_data["subject"], data.validated_data["teacher"],
                term=_asked_term(request),
            )
        except teaching.TeachingError as exc:
            return _refusal(exc)
        return Response(status=204)


class TeachingReleaseView(APIView):
    permission_classes = [CanConfigureSchool]

    def delete(self, request, pk):
        try:
            teaching.release(school_of(request), request.user, pk)
        except teaching.TeachingError as exc:
            return _refusal(exc)
        return Response(status=204)
