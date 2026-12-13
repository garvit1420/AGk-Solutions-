from django.urls import path

from . import api

urlpatterns = [
    path("meta/", api.MetaView.as_view(), name="documents-meta"),
    path("projects/", api.ProjectListView.as_view(), name="documents-projects"),
    path("projects/<int:pk>/", api.ProjectDetailView.as_view(), name="documents-project"),
    path("projects/<int:pk>/duplicate/", api.DuplicateProjectView.as_view(), name="documents-duplicate"),
    path("projects/<int:pk>/starter/", api.ApplyStarterView.as_view(), name="documents-starter"),
    path("projects/<int:pk>/import-template/", api.ImportTemplateView.as_view(), name="documents-import"),
    path("projects/<int:pk>/assets/", api.AssetUploadView.as_view(), name="documents-assets"),
    path("projects/<int:pk>/sources/", api.SourceListView.as_view(), name="documents-sources"),
    path("projects/<int:pk>/sync-erp/", api.SyncErpView.as_view(), name="documents-sync-erp"),
    path("projects/<int:pk>/readiness/", api.ReadinessView.as_view(), name="documents-readiness"),
    path("projects/<int:pk>/preview/", api.PreviewView.as_view(), name="documents-preview"),
    path("projects/<int:pk>/generate/", api.GenerateView.as_view(), name="documents-generate"),
    path("projects/<int:pk>/runs/", api.RunListView.as_view(), name="documents-runs"),
    path("assets/<int:pk>/", api.AssetFileView.as_view(), name="documents-asset"),
    path("sources/<int:pk>/", api.SourceDetailView.as_view(), name="documents-source"),
    path("sources/<int:pk>/export/", api.SourceExportView.as_view(), name="documents-source-export"),
    path("sources/<int:pk>/replace/", api.SourceReplaceView.as_view(), name="documents-source-replace"),
    path("sources/<int:pk>/cell/", api.SourceCellView.as_view(), name="documents-source-cell"),
    path("runs/<int:pk>/", api.RunDetailView.as_view(), name="documents-run"),
    path("runs/<int:pk>/documents/", api.RunDocumentsView.as_view(), name="documents-run-documents"),
    path("runs/<int:pk>/approve/", api.ApproveRunView.as_view(), name="documents-run-approve"),
    path("runs/<int:pk>/export/", api.RunExportView.as_view(), name="documents-run-export"),
    path("runs/<int:pk>/review/", api.RunReviewView.as_view(), name="documents-run-review"),
    path("documents/<int:pk>/approve/", api.ApproveDocumentView.as_view(), name="documents-doc-approve"),
    path("documents/<int:pk>/exclude/", api.ExcludeDocumentView.as_view(), name="documents-doc-exclude"),
]
