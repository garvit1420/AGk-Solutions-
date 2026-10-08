"""Production settings. Student records are sensitive, so these are strict."""

from .base import *  # noqa: F403
from .base import env

DEBUG = False
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# --- HTTPS ---
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# Keeps connections warm instead of reconnecting on every request.
DATABASES["default"]["CONN_MAX_AGE"] = 60  # noqa: F405

ADMINS = [("AGK Solutions", env("ADMIN_EMAIL", default="admin@example.com"))]

LOGGING["handlers"]["mail_admins"] = {  # noqa: F405
    "class": "django.utils.log.AdminEmailHandler",
    "level": "ERROR",
}
LOGGING["loggers"]["django.request"] = {  # noqa: F405
    "handlers": ["console", "mail_admins"],
    "level": "ERROR",
    "propagate": False,
}
