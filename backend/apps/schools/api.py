import csv
import io

from django.db.models import Count, OuterRef, Q, Subquery
from django.http import HttpResponse
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.permissions import CanConfigureSchool, IsSchoolStaff
from apps.audit.models import AuditLog
from apps.api.viewsets import ConfigurableResourceViewSet
from apps.core.tenancy import school_of
from apps.ingestion.sheets import SheetError
from apps.ingestion.validators import validate_spreadsheet

from . import guardians, importer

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
        term = self.request.query_params.get("term", "")
        if term.isdigit():
            # Only the sections that sit exams in the term being looked at.
            sitting = Section.objects.filter(exams__component__term_id=term).values("pk")
            queryset = queryset.filter(pk__in=sitting)
        return queryset


class StudentViewSet(ConfigurableResourceViewSet):
    queryset = Student.objects.all()
    serializer_class = StudentSerializer

    def get_permissions(self):
        if self.action == "classes":
            return [IsSchoolStaff()]
        return super().get_permissions()

    @action(detail=False, methods=["get"])
    def classes(self, request):
        """The sections this user may look at, with how many students each has.

        The Students page shows one class at a time, so this is its list of tabs.
        """
        school = school_of(request)
        sections = (
            Section.objects.filter(school=school)
            .select_related("class_level")
            .annotate(
                student_total=Count(
                    "enrolments",
                    filter=Q(
                        enrolments__academic_year__is_current=True,
                        enrolments__status=Enrolment.Status.ACTIVE,
                    ),
                )
            )
            .order_by("class_level__number", "name")
        )
        return Response(
            [
                {
                    "id": s.pk,
                    "label": str(s),
                    "semester": s.class_level.number,
                    "branch": s.name,
                    "students": s.student_total,
                    "mine": s.class_teacher_id == request.user.pk,
                }
                for s in sections
            ]
        )

    def get_queryset(self):
        queryset = super().get_queryset()

        # This year's place of each student, so the list can show roll numbers and be
        # cut down to one class.
        current = Enrolment.objects.filter(
            student=OuterRef("pk"), academic_year__is_current=True, status=Enrolment.Status.ACTIVE
        )
        queryset = queryset.annotate(
            roll_number=Subquery(current.values("roll_number")[:1]),
            section=Subquery(current.values("section_id")[:1]),
        )
        section = self.request.query_params.get("section", "")
        if section.isdigit():
            queryset = queryset.filter(section=int(section)).order_by("roll_number", "first_name")

        # One semester, one branch (the section's name), or both.
        semester = self.request.query_params.get("semester", "")
        branch = self.request.query_params.get("branch", "")
        if (semester.isdigit() or branch) and not section.isdigit():
            sections = Section.objects.filter(school=school_of(self.request))
            if semester.isdigit():
                sections = sections.filter(class_level__number=int(semester))
            if branch:
                sections = sections.filter(name=branch)
            queryset = queryset.filter(section__in=sections.values("pk")).order_by(
                "section", "roll_number", "first_name"
            )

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


class StudentTemplateView(APIView):
    """The blank student sheet, with the column headings the importer expects."""

    permission_classes = [CanConfigureSchool]

    def get(self, request):
        response = HttpResponse(
            importer.template_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="student-list-template.xlsx"'
        return response


class StudentUploadView(APIView):
    """Creates students and their enrolments from a filled sheet.

    Only the principal and school admins may do this. A sheet with any invalid
    row is rejected whole and reports every problem row at once.
    """

    permission_classes = [CanConfigureSchool]
    throttle_scope = "uploads"

    def post(self, request):
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return Response({"detail": "Attach the student sheet as 'file'."}, status=400)
        try:
            validate_spreadsheet(uploaded)
        except Exception as exc:  # Django's ValidationError carries a message list
            return Response({"detail": " ".join(getattr(exc, "messages", [str(exc)]))}, status=400)

        try:
            batch, result = importer.import_student_sheet(school_of(request), uploaded, request.user)
        except importer.NoCurrentYear as exc:
            return Response({"detail": str(exc)}, status=409)
        except SheetError as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(
            {
                "batch": batch.pk,
                "status": batch.status,
                "rows_total": result.rows_total,
                "rows_imported": result.students_created,
                "classes_created": result.classes_created,
                "sections_created": result.sections_created,
                "errors": result.errors,
            },
            status=400 if result.errors else 200,
        )

class StudentLoginSummaryView(APIView):
    """How many students already have their own login, and how many are waiting."""

    permission_classes = [CanConfigureSchool]

    def get(self, request):
        return Response(guardians.student_summary(school_of(request)))


class StudentLoginCreateView(APIView):
    """Creates a login for every student who has none. Passwords are shown once."""

    permission_classes = [CanConfigureSchool]
    throttle_scope = "uploads"

    def post(self, request):
        school = school_of(request)
        logins = guardians.create_student_logins(school)
        if logins:
            AuditLog.objects.create(
                school=school,
                actor=request.user,
                action=AuditLog.Action.STUDENT_LOGINS_CREATED,
                summary=f"Created {len(logins)} student logins",
                target_model="accounts.User",
                after={"logins": len(logins)},
            )
        # The only copy of these passwords: offered once as a file to hand out.
        sheet = io.StringIO()
        writer = csv.writer(sheet)
        writer.writerow(["username", "password"])
        writer.writerows([row["username"], row["password"]] for row in logins)
        return Response(
            {
                "created": len(logins),
                "logins": logins,
                "csv": sheet.getvalue(),
                **guardians.student_summary(school),
            }
        )
