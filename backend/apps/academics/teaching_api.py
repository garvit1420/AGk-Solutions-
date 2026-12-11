"""API for teachers choosing the classes they teach (see ``teaching.py``)."""

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import CanEnterMarks
from apps.core.tenancy import school_of

from . import teaching


class ClaimSerializer(serializers.Serializer):
    section = serializers.IntegerField(min_value=1)
    subject = serializers.IntegerField(min_value=1)


def _refusal(exc):
    return Response({"detail": str(exc)}, status=exc.status)


class TeachingView(APIView):
    """GET the picker; POST to choose a class."""

    permission_classes = [CanEnterMarks]

    def get(self, request):
        try:
            return Response(teaching.overview(school_of(request), request.user))
        except teaching.TeachingError as exc:
            return _refusal(exc)

    def post(self, request):
        data = ClaimSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            assignment = teaching.claim(
                school_of(request), request.user, data.validated_data["section"], data.validated_data["subject"]
            )
        except teaching.TeachingError as exc:
            return _refusal(exc)
        return Response(
            {"assignment_id": assignment.pk, "detail": f"You now teach {assignment.subject.name} in {assignment.section}."},
            status=201,
        )


class TeachingReleaseView(APIView):
    permission_classes = [CanEnterMarks]

    def delete(self, request, pk):
        try:
            teaching.release(school_of(request), request.user, pk)
        except teaching.TeachingError as exc:
            return _refusal(exc)
        return Response(status=204)
