"""Report cards for parents.

A parent may open a marksheet only if it belongs to one of their own children
and the school has **published** it. Drafts do not exist as far as a parent can
tell (404), and a withheld result, held back for unpaid fees, says so (403)
without revealing any marks.
"""

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import IsPortalStudent
from apps.core.tenancy import school_of

from .api import AnnualReportCardView, ReportCardView
from .models import AnnualResult, TermResult


def _own_published(model, request, pk, related):
    """The parent's own result, or 404. Returns (result, hold_response_or_None)."""
    result = get_object_or_404(
        model.objects.select_related(*related),
        pk=pk,
        school=school_of(request),
        enrolment__student__guardian_links__user=request.user,
        status__in=[model.Status.PUBLISHED, model.Status.WITHHELD],
    )
    if result.status == model.Status.WITHHELD:
        reason = result.withheld_reason or "Fees are pending."
        return result, Response(
            {"detail": f"This grade card is on hold: {reason} The college will release it once it is cleared."},
            status=403,
        )
    return result, None


class ParentTermReportCardView(APIView):
    permission_classes = [IsPortalStudent]

    def get(self, request, pk):
        result, hold = _own_published(
            TermResult,
            request,
            pk,
            (
                "enrolment__student",
                "enrolment__section__class_level",
                "enrolment__section__class_teacher",
                "term__exam_scheme__grade_scale",
                "academic_year",
                "published_by",
            ),
        )
        return hold or ReportCardView.build(school_of(request), result)


class ParentAnnualReportCardView(APIView):
    permission_classes = [IsPortalStudent]

    def get(self, request, pk):
        result, hold = _own_published(
            AnnualResult,
            request,
            pk,
            (
                "enrolment__student",
                "enrolment__section__class_level",
                "enrolment__section__class_teacher",
                "exam_scheme__grade_scale",
                "academic_year",
            ),
        )
        return hold or AnnualReportCardView.build(school_of(request), result)
