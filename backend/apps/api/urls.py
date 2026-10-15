from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.academics import api as academics_api
from apps.exams import api as exams_api
from apps.fees import api as fees_api
from apps.reports import api as reports_api
from apps.schools import api as schools_api
from apps.validation import api as validation_api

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
    path("terms/", academics_api.TermListView.as_view(), name="terms"),
    path("dashboard/", reports_api.DashboardView.as_view(), name="dashboard"),
    # Fees and eligibility
    path("fees/", fees_api.FeeStatusView.as_view(), name="fees"),
    path("fees/eligibility/compute/", fees_api.ComputeEligibilityView.as_view(), name="eligibility-compute"),
    path("fees/eligibility/<int:pk>/override/", fees_api.OverrideEligibilityView.as_view(), name="eligibility-override"),
    path("fees/demo-payment/", fees_api.DemoPaymentView.as_view(), name="demo-payment"),
    path("fees/reminders/", fees_api.FeeReminderView.as_view(), name="fee-reminders"),
    path("fees/upload/", fees_api.FeeUploadView.as_view(), name="fee-upload"),
    # Exams and marks
    path("exams/", exams_api.ExamListView.as_view(), name="exams"),
    path("exams/pending-teachers/", exams_api.ExamPendingTeachersView.as_view(), name="pending-teachers"),
    path("exams/<int:pk>/sheet/", exams_api.ExamSheetView.as_view(), name="exam-sheet"),
    path("exams/<int:pk>/template/", exams_api.ExamTemplateView.as_view(), name="exam-template"),
    path("exams/<int:pk>/upload/", exams_api.ExamUploadView.as_view(), name="exam-upload"),
    path("exams/<int:pk>/record/", exams_api.ExamRecordView.as_view(), name="exam-record"),
    # Discrepancy engine
    path("validation/rules/", validation_api.RuleListView.as_view(), name="validation-rules"),
    path("validation/run/", validation_api.RunValidationView.as_view(), name="validation-run"),
    path("validation/summary/", validation_api.ValidationSummaryView.as_view(), name="validation-summary"),
    path("validation/demo-check/", validation_api.DemoCheckView.as_view(), name="validation-demo-check"),
    path("discrepancies/", validation_api.DiscrepancyListView.as_view(), name="discrepancies"),
    path("discrepancies/<int:pk>/close/", validation_api.CloseDiscrepancyView.as_view(), name="discrepancy-close"),
    # Results
    path("results/", reports_api.ResultListView.as_view(), name="results"),
    path("results/compute/", reports_api.ComputeResultsView.as_view(), name="results-compute"),
    path("results/publish/", reports_api.PublishResultsView.as_view(), name="results-publish"),
    path("results/<int:pk>/report-card/", reports_api.ReportCardView.as_view(), name="report-card"),
    path("results/ptm/", reports_api.PtmSheetView.as_view(), name="ptm-sheet"),
    path("results/admit-cards/", reports_api.AdmitCardView.as_view(), name="admit-cards"),
    path("results/annual/", reports_api.AnnualListView.as_view(), name="annual-results"),
    path("results/annual/compute/", reports_api.AnnualComputeView.as_view(), name="annual-compute"),
    path("results/annual/publish/", reports_api.AnnualPublishView.as_view(), name="annual-publish"),
    path("results/annual/<int:pk>/report-card/", reports_api.AnnualReportCardView.as_view(), name="annual-report-card"),
    path("", include(router.urls)),
]
