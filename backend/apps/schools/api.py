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


class AcademicYearViewSet(ConfigurableResourceViewSet):
    queryset = AcademicYear.objects.all()
    serializer_class = AcademicYearSerializer


class ClassLevelViewSet(ConfigurableResourceViewSet):
    # Explicit order_by: Django ignores Meta.ordering once a query is grouped.
    queryset = ClassLevel.objects.annotate(section_count=Count("sections")).order_by("number")
    serializer_class = ClassLevelSerializer


class SectionViewSet(ConfigurableResourceViewSet):
    # Counts only this year's active students; enrolments from past years and
    # students who have left stay attached to the section for history.
    queryset = Section.objects.select_related("class_level", "class_teacher").annotate(
        student_count=Count(
            "enrolments",
            filter=Q(
                enrolments__status=Enrolment.Status.ACTIVE,
                enrolments__academic_year__is_current=True,
            ),
        )
    ).order_by("class_level__number", "name")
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

    def get_queryset(self):
        queryset = super().get_queryset()
        for param, field in (("section", "section_id"), ("academic_year", "academic_year_id")):
            value = self.request.query_params.get(param)
            if value:
                queryset = queryset.filter(**{field: value})
        return queryset
