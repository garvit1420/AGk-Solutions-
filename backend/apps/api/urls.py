from django.db import transaction
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.academics import api as academics_api
from apps.analysis import views as analysis_views
from apps.analysis.assistant import api as assistant_api
from apps.academics import school_setup_api, teaching_api
from apps.exams import api as exams_api
from apps.exams import teacher_api
from apps.fees import api as fees_api
from apps.fees import parent_api
from apps.fees import student_api as student_fees
from apps.queries import api as queries
from apps.reports import marksheet
from apps.schools import profile_api
from apps.reports import api as reports_api
from apps.reports import class_api, college_api
from apps.reports import parent_api as reports_parent_api
from apps.schools import api as schools_api
from apps.validation import api as validation_api
from apps.validation import fix_requests
from apps.audit import api as audit_api

from apps.core.api import SettingsView
from apps.core.features import gated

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
    path("auth/change-password/", views.ChangePasswordView.as_view(), name="change-password"),
    path("settings/", SettingsView.as_view(), name="settings"),
    # Student onboarding. Listed before the router so "template" and "upload"
    # are not mistaken for a student id.
    path("students/template/", schools_api.StudentTemplateView.as_view(), name="student-template"),
    path("students/upload/", schools_api.StudentUploadView.as_view(), name="student-upload"),
    path("terms/", academics_api.TermListView.as_view(), name="terms"),
    # School setup: year, subjects, exam structure, papers
    path("setup/", school_setup_api.SetupStatusView.as_view(), name="setup"),
    path("setup/year/", school_setup_api.SetupYearView.as_view(), name="setup-year"),
    path("setup/subjects/", school_setup_api.SetupSubjectsView.as_view(), name="setup-subjects"),
    path("setup/scheme/", school_setup_api.SetupSchemeView.as_view(), name="setup-scheme"),
    path("setup/papers/", school_setup_api.SetupPapersView.as_view(), name="setup-papers"),
    # Teachers choose the classes they teach
    path("teaching/", teaching_api.TeachingView.as_view(), name="teaching"),
    path("teaching/<int:pk>/", teaching_api.TeachingReleaseView.as_view(), name="teaching-release"),
    path("dashboard/", reports_api.DashboardView.as_view(), name="dashboard"),
    # Fees and eligibility
    path("fees/", gated("fees", fees_api.FeeStatusView.as_view()), name="fees"),
    path("fees/eligibility/compute/", gated("fees", fees_api.ComputeEligibilityView.as_view()), name="eligibility-compute"),
    path("fees/eligibility/<int:pk>/override/", gated("fees", fees_api.OverrideEligibilityView.as_view()), name="eligibility-override"),
    path("fees/demo-payment/", gated("fees", fees_api.DemoPaymentView.as_view()), name="demo-payment"),
    path("fees/reminders/", gated("fees", fees_api.FeeReminderView.as_view()), name="fee-reminders"),
    path("fees/upload/", gated("fees", fees_api.FeeUploadView.as_view()), name="fee-upload"),
    path("fees/receipts/", gated("fees", fees_api.ReceiptFeedView.as_view()), name="fee-receipts"),
    # Parent portal
    path("me/fees/", gated("fees", student_fees.MyFeesView.as_view()), name="my-fees"),
    path("me/fees/pay/", gated("fees", student_fees.MyFeePayView.as_view()), name="my-fees-pay"),
    path("me/fees/verify/", gated("fees", student_fees.MyFeeVerifyView.as_view()), name="my-fees-verify"),
    path(
        "me/fees/receipts/<int:pk>/pdf/",
        gated("fees", student_fees.MyReceiptPdfView.as_view()),
        name="my-receipt-pdf",
    ),
    # Not gated: a payment already taken must be recorded whatever the flag says.
    path("payments/razorpay/webhook/", student_fees.RazorpayWebhookView.as_view(), name="razorpay-webhook"),
    path("me/queries/", queries.MyQueryListView.as_view(), name="my-queries"),
    path("me/queries/<int:pk>/", queries.MyQueryDetailView.as_view(), name="my-query"),
    path("me/queries/<int:pk>/withdraw/", queries.MyQueryWithdrawView.as_view(), name="my-query-withdraw"),
    path("me/queries/<int:pk>/verify/", queries.MyQueryVerifyFeeView.as_view(), name="my-query-verify"),
    path("me/queries/<int:pk>/proofs/<int:proof_id>/", queries.MyQueryProofView.as_view(), name="my-query-proof"),
    path("me/copies/<int:grant_id>/pages/<int:number>/", queries.MyCopyPageView.as_view(), name="my-copy-page"),
    path("papers/<int:pk>/scanned-copies/", queries.ScannedCopyView.as_view(), name="scanned-copies"),
    path("queries/", queries.QueryInboxView.as_view(), name="query-inbox"),
    path("queries/<int:pk>/", queries.QueryReviewView.as_view(), name="query-review"),
    path("queries/<int:pk>/status/", queries.QueryStatusView.as_view(), name="query-status"),
    path(
        "queries/<int:pk>/resolve-with-marks/",
        queries.QueryResolveMarksView.as_view(),
        name="query-resolve-marks",
    ),
    path("queries/<int:pk>/proofs/<int:proof_id>/", queries.QueryReviewProofView.as_view(), name="query-proof"),
    path("me/profile/", profile_api.MyProfileView.as_view(), name="my-profile"),
    path("me/photo/", profile_api.MyPhotoView.as_view(), name="my-photo"),
    path("me/marksheet/<int:semester>/pdf/", marksheet.MyMarksheetView.as_view(), name="my-marksheet"),
    path("exam-cell/students/", profile_api.ExamCellStudentsView.as_view(), name="exam-cell-students"),
    path("exam-cell/students/<int:pk>/photo/", profile_api.ExamCellPhotoView.as_view(), name="exam-cell-photo"),
    path("parent/children/", gated("fees", parent_api.ChildrenView.as_view()), name="parent-children"),
    path("parent/pay/", gated("fees", parent_api.PayView.as_view()), name="parent-pay"),
    path("parent/pay/verify/", gated("fees", parent_api.VerifyPaymentView.as_view()), name="parent-pay-verify"),
    path("parent/report-card/term/<int:pk>/", reports_parent_api.ParentTermReportCardView.as_view(), name="parent-term-card"),
    path("parent/report-card/annual/<int:pk>/", reports_parent_api.ParentAnnualReportCardView.as_view(), name="parent-annual-card"),
    path("students-login/summary/", schools_api.StudentLoginSummaryView.as_view(), name="student-login-summary"),
    path("students-login/create/", schools_api.StudentLoginCreateView.as_view(), name="student-login-create"),
    # Exams and marks
    path("exams/", exams_api.ExamListView.as_view(), name="exams"),
    path("exams/pending-teachers/", exams_api.ExamPendingTeachersView.as_view(), name="pending-teachers"),
    path("exams/<int:pk>/sheet/", exams_api.ExamSheetView.as_view(), name="exam-sheet"),
    path("exams/<int:pk>/template/", exams_api.ExamTemplateView.as_view(), name="exam-template"),
    path("exams/<int:pk>/upload/", exams_api.ExamUploadView.as_view(), name="exam-upload"),
    path("exams/<int:pk>/record/", exams_api.ExamRecordView.as_view(), name="exam-record"),
    # College model: teacher marks entry
    path("papers/", teacher_api.PaperListView.as_view(), name="papers"),
    path("papers/<int:pk>/roster/", teacher_api.RosterView.as_view(), name="paper-roster"),
    path("papers/<int:pk>/marks/", teacher_api.MarkEntryView.as_view(), name="paper-mark"),
    path("papers/<int:pk>/marks/bulk/", teacher_api.BulkMarkView.as_view(), name="paper-marks-bulk"),
    path("papers/<int:pk>/template/", teacher_api.PaperTemplateView.as_view(), name="paper-template"),
    path("papers/<int:pk>/upload/", teacher_api.PaperUploadView.as_view(), name="paper-upload"),
    path("marks/<int:pk>/", teacher_api.MarkUpdateView.as_view(), name="mark-update"),
    path("marks/<int:pk>/history/", teacher_api.MarkHistoryView.as_view(), name="mark-history"),
    # College model: results for students and teachers
    path("me/terms/", college_api.MyTermsView.as_view(), name="my-terms"),
    path("me/stats/", college_api.MyStatsView.as_view(), name="my-stats"),
    path("me/semesters/", college_api.MySemestersView.as_view(), name="my-semesters"),
    path("me/tabulation/", college_api.MyTabulationView.as_view(), name="my-tabulation"),
    path("me/subjects/", college_api.MySubjectsView.as_view(), name="my-subjects"),
    path("me/subjects/<int:pk>/", college_api.MySubjectDetailView.as_view(), name="my-subject"),
    path("teacher/results/", college_api.TeacherResultsView.as_view(), name="teacher-results"),
    path("results/<int:pk>/feedback/", college_api.ResultFeedbackView.as_view(), name="result-feedback"),
    # AI study analysis (students only)
    path("me/assistant/messages/", assistant_api.MessagesView.as_view(), name="assistant-messages"),
    # Outside the request transaction: a slow model call must not hold the database.
    path(
        "me/assistant/chat/",
        transaction.non_atomic_requests(assistant_api.ChatView.as_view()),
        name="assistant-chat",
    ),
    path("me/feedback/", analysis_views.MyFeedbackListView.as_view(), name="my-feedback"),
    path("me/feedback/<int:pk>/", analysis_views.MyFeedbackDetailView.as_view(), name="my-feedback-detail"),
    path("papers/<int:pk>/analysis-batches/", analysis_views.PaperBatchView.as_view(), name="analysis-batches"),
    path("papers/<int:pk>/extract-text/", analysis_views.ExtractTextView.as_view(), name="extract-text"),
    path("papers/<int:pk>/analysis-summary/", analysis_views.PaperSummaryView.as_view(), name="analysis-summary"),
    path("analysis-batches/<int:pk>/", analysis_views.BatchDetailView.as_view(), name="analysis-batch"),
    path("analysis-batches/<int:pk>/release/", analysis_views.BatchReleaseView.as_view(), name="batch-release"),
    path("analysis-batches/<int:pk>/cancel/", analysis_views.BatchCancelView.as_view(), name="batch-cancel"),
    path("analyses/<int:pk>/", analysis_views.AnalysisReviewView.as_view(), name="analysis-review"),
    path("analyses/<int:pk>/release/", analysis_views.AnalysisReleaseView.as_view(), name="analysis-release"),
    path("analyses/<int:pk>/sheet/", analysis_views.AnalysisSheetView.as_view(), name="analysis-sheet"),
    path("analyses/<int:pk>/marks/", analysis_views.AnalysisMarksView.as_view(), name="analysis-marks"),
    path("me/weaknesses/", analysis_views.WeaknessListView.as_view(), name="weaknesses"),
    # Discrepancy engine
    path("validation/rules/", validation_api.RuleListView.as_view(), name="validation-rules"),
    path("validation/run/", validation_api.RunValidationView.as_view(), name="validation-run"),
    path("validation/summary/", validation_api.ValidationSummaryView.as_view(), name="validation-summary"),
    path("validation/demo-check/", validation_api.DemoCheckView.as_view(), name="validation-demo-check"),
    path("discrepancies/", validation_api.DiscrepancyListView.as_view(), name="discrepancies"),
    path("discrepancies/<int:pk>/remove-entry/", fix_requests.RemoveWrongEntryView.as_view(), name="discrepancy-remove-entry"),
    path("audit/", audit_api.AuditLogView.as_view(), name="audit-log"),
    path("fix-requests/", fix_requests.FixRequestView.as_view(), name="fix-requests"),
    path("fix-requests/updates/", fix_requests.FixUpdatesView.as_view(), name="fix-request-updates"),
    path("fix-requests/mine/", fix_requests.MyFixRequestsView.as_view(), name="my-fix-requests"),
    path("fix-requests/<int:pk>/check/", fix_requests.CheckFixView.as_view(), name="fix-request-check"),
    path("discrepancies/<int:pk>/close/", validation_api.CloseDiscrepancyView.as_view(), name="discrepancy-close"),
    # Results
    path("results/", reports_api.ResultListView.as_view(), name="results"),
    path("results/compute/", reports_api.ComputeResultsView.as_view(), name="results-compute"),
    path("results/publish/", reports_api.PublishResultsView.as_view(), name="results-publish"),
    path("results/<int:pk>/report-card/", reports_api.ReportCardView.as_view(), name="report-card"),
    path("results/ptm/", reports_api.PtmSheetView.as_view(), name="ptm-sheet"),
    # The class teacher's own class
    path("class/sheet/", class_api.ClassSheetView.as_view(), name="class-sheet"),
    path("class/compute/", class_api.ClassComputeView.as_view(), name="class-compute"),
    path("class/remark/<int:pk>/", class_api.ClassRemarkView.as_view(), name="class-remark"),
    path("class/attendance/<int:pk>/", gated("attendance", class_api.ClassAttendanceView.as_view()), name="class-attendance"),
    path("results/admit-cards/", reports_api.AdmitCardView.as_view(), name="admit-cards"),
    path("results/annual/", reports_api.AnnualListView.as_view(), name="annual-results"),
    path("results/annual/compute/", reports_api.AnnualComputeView.as_view(), name="annual-compute"),
    path("results/annual/publish/", reports_api.AnnualPublishView.as_view(), name="annual-publish"),
    path("results/annual/<int:pk>/report-card/", reports_api.AnnualReportCardView.as_view(), name="annual-report-card"),
    # Document studio: configurable ID cards, admit cards and results
    path("documents/", include("apps.documents.urls")),
    path("", include(router.urls)),
]
