"""Settings shared by every environment. Environment modules only override what differs."""

from pathlib import Path

import environ

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BACKEND_DIR.parent

env = environ.Env()
# Real environment variables always win over the optional local .env file.
environ.Env.read_env(REPO_ROOT / ".env")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.identity",
    "apps.audit",
    "apps.module_registry",
    "apps.organization",
    "apps.access_control",
    "apps.regulatory_framework",
    "apps.evidence",
    "apps.evaluation_engine",
    "apps.curriculum",
    "apps.learning_outcomes",
    "apps.improvement_plans",
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "apps.access_control.backends.RoleBackend",
]

MIDDLEWARE = [
    "common.request_context.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.identity.middleware.UserLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("CURMAN_DB_NAME", default="curman"),
        "USER": env("CURMAN_DB_USER", default="curman"),
        "PASSWORD": env("CURMAN_DB_PASSWORD", default=""),
        "HOST": env("CURMAN_DB_HOST", default="localhost"),
        "PORT": env("CURMAN_DB_PORT", default="5433"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": True,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "identity.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Internationalization: Spanish is the institutional default, English is supported.
LANGUAGE_CODE = "es"
LANGUAGES = [
    ("es", "Español"),
    ("en", "English"),
]
LOCALE_PATHS = [BACKEND_DIR / "locale"]
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BACKEND_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Private storage for evidence files. It is never served as static or media content.
EVIDENCE_MAX_BYTES = env.int("CURMAN_EVIDENCE_MAX_BYTES", default=20 * 1024 * 1024)
PRIVATE_STORAGE_ROOT = Path(env("CURMAN_PRIVATE_STORAGE_ROOT", default=str(REPO_ROOT / "private")))

# Minimum verification level that regulatory content (versions, structure, source instruments,
# applicability rules) needs to be published or to decide applicability officially:
# "institutionally_validated" or "officially_verified". An institutional decision.
REGULATORY_MIN_VERIFICATION = env(
    "CURMAN_REGULATORY_MIN_VERIFICATION", default="institutionally_validated"
)

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# The React client reads the CSRF cookie to send it back in the X-CSRFToken header.
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "DENY"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "PAGE_SIZE": 25,
    "EXCEPTION_HANDLER": "common.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"login": "10/min"},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "CurMan API",
    "DESCRIPTION": "Plataforma institucional de gestión de calidad académica.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "FrameworkVersionStatusEnum": "apps.regulatory_framework.models.VersionStatus",
        "EvaluationModelStatusEnum": "apps.evaluation_engine.models.ModelStatus",
        "OpenClosedStatusEnum": "apps.evaluation_engine.models.EvaluationStatus",
        "CurriculumVersionStatusEnum": "apps.curriculum.models.VersionStatus",
        "ImprovementPlanStatusEnum": "apps.improvement_plans.models.PlanStatus",
        "ImprovementActionStatusEnum": "apps.improvement_plans.models.ActionStatus",
        "EvidenceVerificationStatusEnum": "apps.evidence.models.VerificationStatus",
        "RegulatoryVerificationStatusEnum": "apps.regulatory_framework.models.VerificationStatus",
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s %(message)s"},
    },
    "filters": {"request_id": {"()": "common.request_context.RequestIdFilter"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
            "filters": ["request_id"],
        }
    },
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO")},
}
