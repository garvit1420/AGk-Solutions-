from django.db.models import Count
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import IsSchoolStaff
from apps.api.viewsets import ConfigurableResourceViewSet
from apps.core.tenancy import school_of

from .models import GradeScale, Subject, Term
from .serializers import GradeScaleSerializer, SubjectSerializer


def resolve_semester(request):
    """The semester named by ?semester= (or in the body), or None for all of them."""
    raw = request.query_params.get("semester")
    if not raw and isinstance(request.data, dict):
        raw = request.data.get("semester")
    if raw in (None, ""):
        return None
    if not str(raw).isdigit():
        raise ValidationError({"semester": "Must be a semester number."})
    return int(raw)


def resolve_department(request):
    """The branch named by ?department=, or None for all of them."""
    raw = request.query_params.get("department")
    if not raw:
        return None
    if not raw.isdigit():
        raise ValidationError({"department": "Must be a branch id."})
    return int(raw)


def resolve_term(request, required=True):
    """The term named by ?term= (or "term" in the body), within the user's school.

    Any year's term may be asked for. Without one, defaults to the earliest term
    of the current year that has exams, which is what every screen wants on first
    load.
    """
    school = school_of(request)
    raw = request.query_params.get("term")
    if not raw and isinstance(request.data, dict):
        raw = request.data.get("term")
    terms = Term.objects.filter(school=school).select_related(
        "exam_scheme__academic_year", "exam_scheme__grade_scale"
    )
    if raw:
        try:
            return terms.get(pk=int(raw))
        except (ValueError, TypeError):
            raise ValidationError({"term": "Must be a term id."}) from None
        except Term.DoesNotExist:
            raise NotFound("Term not found.") from None
    term = (
        terms.filter(exam_scheme__academic_year__is_current=True)
        .annotate(exam_count=Count("components__exams"))
        .filter(exam_count__gt=0)
        .order_by("exam_scheme__name", "sequence")
        .first()
    ) or terms.order_by("exam_scheme__name", "sequence").first()
    if term is None and required:
        raise NotFound("No terms are configured for the current academic year.")
    return term


class TermListView(APIView):
    permission_classes = [IsSchoolStaff]

    def get(self, request):
        terms = (
            Term.objects.filter(school=school_of(request))
            .select_related("exam_scheme")
            .annotate(exam_count=Count("components__exams"))
            .order_by("exam_scheme__academic_year__start_date", "sequence")
        )
        default = resolve_term(request, required=False)
        return Response(
            {
                "default": default.pk if default else None,
                "results": [
                    {
                        "id": t.pk,
                        "name": t.name,
                        "scheme": t.exam_scheme.name,
                        "weight_percent": str(t.weight_percent),
                        "starts_on": t.starts_on,
                        "exam_count": t.exam_count,
                    }
                    for t in terms
                ],
            }
        )


class SubjectViewSet(ConfigurableResourceViewSet):
    queryset = Subject.objects.select_related("class_level")
    serializer_class = SubjectSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        class_level = self.request.query_params.get("class_level")
        if class_level:
            queryset = queryset.filter(class_level_id=class_level)
        return queryset


class GradeScaleViewSet(ConfigurableResourceViewSet):
    queryset = GradeScale.objects.prefetch_related("bands")
    serializer_class = GradeScaleSerializer
