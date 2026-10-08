from apps.api.viewsets import ConfigurableResourceViewSet

from .models import GradeScale, Subject
from .serializers import GradeScaleSerializer, SubjectSerializer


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
