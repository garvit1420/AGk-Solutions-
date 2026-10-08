"""Local development settings. Never use these on a public host."""

from .base import *  # noqa: F403
from .base import env

DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]

INTERNAL_IPS = ["127.0.0.1"]

# The Vite dev server proxies /api to Django, so the browser only ever talks to
# one origin and no CORS configuration is needed. These entries let Django
# accept the forwarded Origin header on unsafe requests.
CSRF_TRUSTED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# The browsable API is a convenient way to explore endpoints by hand during
# development. It is deliberately absent in production.
REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

# Keep the manifest storage out of development: it requires collectstatic to
# have run and makes every missing asset a hard error.
STORAGES = {  # noqa: F405
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Look files up per request, so a fresh `npm run build` is served without
# restarting Django and a missing build is not reported as an error.
WHITENOISE_AUTOREFRESH = True

EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)

LOGGING["root"]["level"] = "DEBUG"  # noqa: F405
