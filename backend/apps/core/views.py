from pathlib import Path

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_safe

from .csp import CONTENT_SECURITY_POLICY

FRONTEND_NOT_BUILT = (
    "The frontend has not been built yet.\n\n"
    "Run `npm run build` in the frontend folder, then reload this page.\n"
    "While developing, use the Vite server at http://127.0.0.1:5173 instead."
)


@require_safe
def spa(request):
    """Returns the React app's index.html for any app route, e.g. /students.

    The request path is never used to locate a file: this view only ever
    reads index.html, so it cannot be steered into serving anything else.
    """
    index = Path(settings.FRONTEND_DIST) / "index.html"
    if not index.is_file():
        return HttpResponse(
            FRONTEND_NOT_BUILT, status=503, content_type="text/plain; charset=utf-8"
        )

    response = HttpResponse(index.read_bytes(), content_type="text/html; charset=utf-8")
    # Each build changes the hashed asset names index.html points at, so the
    # browser must revalidate it rather than reuse a stale copy.
    response["Cache-Control"] = "no-cache"
    response["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    return response
