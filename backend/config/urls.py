from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path

from apps.core.views import spa
from apps.reports.marksheet import VerifyMarksheetView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.api.urls")),
    # Public: the address printed, and QR coded, on a provisional marksheet.
    path("verify/<str:code>/", VerifyMarksheetView.as_view(), name="verify-marksheet"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Every other path is a route inside the React app (/login, /students, ...).
# The server-side prefixes are excluded so that a mistyped API URL is a real
# 404, not the app's HTML page served with status 200.
urlpatterns += [
    re_path(r"^(?!(?:api|admin|media|static|verify)(?:/|$)).*$", spa, name="spa"),
]
