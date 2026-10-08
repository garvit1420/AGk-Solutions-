from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.academics import api as academics_api
from apps.schools import api as schools_api

from . import views

router = DefaultRouter()
router.register("academic-years", schools_api.AcademicYearViewSet, basename="academic-year")
router.register("class-levels", schools_api.ClassLevelViewSet, basename="class-level")
router.register("sections", schools_api.SectionViewSet, basename="section")
router.register("students", schools_api.StudentViewSet, basename="student")
router.register("enrolments", schools_api.EnrolmentViewSet, basename="enrolment")
router.register("subjects", academics_api.SubjectViewSet, basename="subject")
router.register("grade-scales", academics_api.GradeScaleViewSet, basename="grade-scale")

app_name = "api"

urlpatterns = [
    path("auth/session/", views.SessionView.as_view(), name="session"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    path("", include(router.urls)),
]
