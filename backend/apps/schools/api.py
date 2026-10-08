from django.db.models import Count, Q

from apps.api.viewsets import ConfigurableResourceViewSet

from .models import AcademicYear, ClassLevel, Enrolment, Section, Student
from .serializers import (
    AcademicYearSerializer,
    ClassLevelSerializer,
    EnrolmentSerializer,
    SectionSerializer,
    StudentSerializer,
)

# Deleting a student or enrolment cascades into marks and results, destroying a
# child's academic history. These records are deactivated instead, so the
# DELETE verb is not offered for them at all.
NO_DELETE = ["get", "post", "put", "patch", "head", "options"]


class AcademicYearViewSet(ConfigurableResourceViewSet):
    queryset = AcademicYear.objects.all()
    serializer_class = AcademicYearSerializer


class ClassLevelViewSet(ConfigurableResourceViewSet):
    queryset = ClassLevel.objects.annotate(section_count=Count("sections"))
    serializer_class = ClassLevelSerializer


class SectionViewSet(ConfigurableResourceViewSet):
    queryset = Section.objects.select_related("class_level", "class_teacher").annotate(
        student_count=Count("enrolments")
    )
    serializer_class = SectionSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        class_level = self.request.query_params.get("class_level")
        if class_level:
            queryset = queryset.filter(class_level_id=class_level)
        return queryset


class StudentViewSet(ConfigurableResourceViewSet):
    queryset = Student.objects.all()
    serializer_class = StudentSerializer
    http_method_names = NO_DELETE

    def get_queryset(self):
        queryset = super().get_queryset()

        # The ORM binds the term as a parameter, so it can never become SQL.
        term = self.request.query_params.get("search", "").strip()
        if term:
            queryset = queryset.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
                | Q(admission_number__icontains=term)
            )

        active = self.request.query_params.get("active")
        if active in ("true", "false"):
            queryset = queryset.filter(is_active=active == "true")

        return queryset


class EnrolmentViewSet(ConfigurableResourceViewSet):
    queryset = Enrolment.objects.select_related("student", "section", "section__class_level")
    serializer_class = EnrolmentSerializer
    http_method_names = NO_DELETE

    def get_queryset(self):
        queryset = super().get_queryset()
        for param, field in (("section", "section_id"), ("academic_year", "academic_year_id")):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{field: value})
        return queryset
