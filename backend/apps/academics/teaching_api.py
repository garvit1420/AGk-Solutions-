"""API for the principal's teaching assignments page (see ``teaching.py``)."""

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import CanConfigureSchool
from apps.core.tenancy import school_of

from . import teaching


def _refusal(exc):
    return Response({"detail": str(exc)}, status=exc.status)


class TeachingView(APIView):
    permission_classes = [CanConfigureSchool]

    def get(self, request):
        try:
            return Response(teaching.overview(school_of(request)))
        except teaching.TeachingError as exc:
            return _refusal(exc)


class TeachingReleaseView(APIView):
    permission_classes = [CanConfigureSchool]

    def delete(self, request, pk):
        try:
            teaching.release(school_of(request), request.user, pk)
        except teaching.TeachingError as exc:
            return _refusal(exc)
        return Response(status=204)
