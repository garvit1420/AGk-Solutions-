"""Settings shared by every environment. Environment-specific files import from here."""

from pathlib import Path

import environ

from apps.core.csp import add_frontend_headers

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])


# --- Applications ---------------------------------------------------------

DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
]

THIRD_PARTY_APPS = [
    "rest_framework",
]

LOCAL_APPS = [
    "apps.core",
    "apps.api",
    "apps.accounts",
    "apps.schools",
    "apps.academics",
    "apps.fees",
    "apps.exams",
    "apps.ingestion",
    "apps.validation",
    "apps.reports",
    "apps.audit",
    "apps.analysis",
    "apps.queries",
    "apps.documents",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS


# --- Middleware -----------------------------------------------------------

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# --- Database -------------------------------------------------------------
# Driven entirely by DATABASE_URL so switching SQLite -> PostgreSQL is a
# one-line change with no code edits.

DATABASES = {"default": env.db("DATABASE_URL", default="sqlite:///db.sqlite3")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True

# A relative SQLite path would otherwise resolve against whatever directory the
# server is started from, and starting it from the wrong folder would silently
# create a fresh, empty database. Anchor it to the backend folder instead.
if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
    _sqlite_name = DATABASES["default"]["NAME"]
    if _sqlite_name and _sqlite_name != ":memory:" and not Path(_sqlite_name).is_absolute():
        DATABASES["default"]["NAME"] = BASE_DIR / _sqlite_name

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Authentication -------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"

# Argon2 first: it is the strongest hasher Django ships with. The others stay
# listed so existing hashes keep verifying and get upgraded on next login.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# The React app owns sign-in. Only the Django admin keeps its own login page.
LOGIN_URL = "/login"


# --- Sessions and cookies -------------------------------------------------

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_AGE = 60 * 60 * 8  # one working day

CSRF_COOKIE_HTTPONLY = False  # must stay readable for the JS fetch header
CSRF_COOKIE_SAMESITE = "Lax"


# --- Security defaults ----------------------------------------------------
# Transport-level hardening (HSTS, SSL redirect) lives in prod.py, since it
# would break local HTTP development.

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"


# --- Internationalisation -------------------------------------------------

LANGUAGE_CODE = "en-in"
TIME_ZONE = env("TIME_ZONE", default="Asia/Kolkata")
USE_I18N = True
USE_TZ = True


# --- Static and media -----------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}


# --- The React app --------------------------------------------------------
# `npm run build` in the frontend folder writes the app to frontend/dist.
# WhiteNoise serves its files (JS, CSS, fonts) at the site root, and
# apps.core.views.spa returns its index.html for every app route such as
# /students, so the whole system runs from this one Django process.

FRONTEND_DIST = Path(env("FRONTEND_DIST", default=BASE_DIR.parent / "frontend" / "dist"))
WHITENOISE_ROOT = FRONTEND_DIST
WHITENOISE_ADD_HEADERS_FUNCTION = add_frontend_headers


# --- Email ----------------------------------------------------------------

EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@example.com")


# --- REST API -------------------------------------------------------------
# Session authentication rather than tokens in browser storage: the session
# cookie is HttpOnly, so no JavaScript on the page can read it, and a session
# can be revoked server-side. A JWT held in localStorage has neither property.

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Fails closed: an endpoint that forgets to declare permissions requires
    # login rather than allowing anonymous access.
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.api.pagination.DefaultPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        # Caps password guessing against the login endpoint.
        "login": "10/min",
        "uploads": "30/hour",
        "payments": "20/hour",
        "queries": "20/hour",
        "marksheet": "30/hour",
        "verify": "30/min",
        # The document studio uploads many small files (sources, photos, logos).
        "document_uploads": "300/hour",
    },
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
    "EXCEPTION_HANDLER": "apps.api.exceptions.exception_handler",
}


# --- Demo mode ----------------------------------------------------------------
# On: seed_demo gives every account the published demo password. Off (default):
# random passwords, written once to DEMO_CREDENTIALS_PATH (git-ignored).

DEMO_MODE = env.bool("DEMO_MODE", default=False)
# The one password of every seeded demo login when DEMO_MODE is on.
DEMO_PASSWORD = env("DEMO_PASSWORD", default="Sunrise@2026")
DEMO_CREDENTIALS_PATH = BASE_DIR / "demo_credentials.csv"


# --- Feature flags ------------------------------------------------------------
# Fees/payments and attendance are out of scope for the college model. Their
# code and tables stay, but their endpoints answer 404 and their discrepancy
# rules do not run unless switched back on here (or per school in the
# settings registry: feature.fees / feature.attendance).

FEATURE_FEES = env.bool("FEATURE_FEES", default=False)
FEATURE_ATTENDANCE = env.bool("FEATURE_ATTENDANCE", default=False)


# --- AI study analysis ----------------------------------------------------------
# Which provider and model run is a school setting (ai.provider, ai.model). The
# key and endpoint are secrets and so come only from the environment.

AI_API_KEY = env("AI_API_KEY", default="")
AI_BASE_URL = env("AI_BASE_URL", default="")
# Only needed when Tesseract (setting ai.ocr) is not on the PATH.
TESSERACT_CMD = env("TESSERACT_CMD", default="")
# "thread": the upload returns at once and a background worker runs the pipeline.
# "sync": the pipeline runs inside the request (tests use this).
ANALYSIS_MODE = env("ANALYSIS_MODE", default="thread")
# Uploaded papers are private: kept outside MEDIA_ROOT, never served by any URL.
PRIVATE_MEDIA_ROOT = Path(env("PRIVATE_MEDIA_ROOT", default=BASE_DIR / "private_media"))


# --- Fee payments ---------------------------------------------------------
# "simulated" approves every parent payment without moving real money. See
# apps/fees/gateway.py for how a real provider plugs in.

PAYMENT_GATEWAY = env("PAYMENT_GATEWAY", default="simulated")
# Only read when PAYMENT_GATEWAY=razorpay. Keep the secret in .env, never in git.
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="")
# The secret set on the Razorpay webhook (URL: /api/payments/razorpay/webhook/).
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="")


# --- Provisional marksheets -----------------------------------------------------
# Printed on the sheet and in its QR code. Empty: taken from the request.
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", default="")
# Optional PDF signing. Without both, the sheet is not signed and does not say so.
MARKSHEET_SIGN_P12 = env("MARKSHEET_SIGN_P12", default="")
MARKSHEET_SIGN_PASSWORD = env("MARKSHEET_SIGN_PASSWORD", default="")


# --- Uploads --------------------------------------------------------------
# Marks sheets are small. A low ceiling is a cheap defence against someone
# exhausting memory or disk with a huge upload.

MAX_UPLOAD_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_UPLOAD_EXTENSIONS = [".xlsx", ".csv"]
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_SIZE_BYTES
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_SIZE_BYTES

# Caps the number of form fields in one POST, which bounds the cost of the
# large mark-entry grids.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 5000


# --- Document studio ------------------------------------------------------
# Discrepancy reviewers for generated documents, as dotted paths to classes
# implementing apps.documents.engine.review.DiscrepancyReviewer. Empty until
# the document discrepancy engine is integrated; drafts then say plainly that
# they have not been verified for discrepancies.

DOCUMENT_DISCREPANCY_REVIEWERS = env.list("DOCUMENT_DISCREPANCY_REVIEWERS", default=[])


# --- Logging --------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{levelname} {asctime} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "apps": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Image and PDF libraries log every chunk they decode at DEBUG level.
        "PIL": {"level": "WARNING"},
        "pypdfium2": {"level": "WARNING"},
    },
}
