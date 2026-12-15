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
    "apps.quality_processes",
    "apps.indicators",
    "apps.notifications",
    "apps.governance",
    "apps.master_tables",
    "apps.workspace",
]

AUTHENTICATION_BACKENDS = [
    "apps.access_control.backends.AccountBackend",
    "apps.access_control.backends.RoleBackend",
]

MIDDLEWARE = [
    "common.request_context.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Sends SECURE_CSP when set (production): Django itself serves only JSON and downloads.
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.identity.middleware.AbsoluteSessionLifetimeMiddleware",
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

STATEMENT_TIMEOUT_MS = env.int("CURMAN_DB_STATEMENT_TIMEOUT_MS", default=0)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("CURMAN_DB_NAME", default="curman"),
        "USER": "curman",
        "PASSWORD": env("CURMAN_DB_PASSWORD", default=""),
        "HOST": env("CURMAN_DB_HOST", default="localhost"),
        "PORT": env("CURMAN_DB_PORT", default="5433"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": True,
        # A ceiling on any one query (0 = none), so a heavy dataset view or report cannot hold
        # a gunicorn worker indefinitely. Compose sets 30 s for the app, none for migrations.
        "OPTIONS": {"options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}"},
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
TIME_ZONE = env("CURMAN_TIME_ZONE", default="UTC")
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
# DOCX/XLSX are ZIP packages: limits against decompression bombs.
EVIDENCE_MAX_UNZIPPED_BYTES = env.int(
    "CURMAN_EVIDENCE_MAX_UNZIPPED_BYTES", default=200 * 1024 * 1024
)
EVIDENCE_MAX_ZIP_ENTRIES = env.int("CURMAN_EVIDENCE_MAX_ZIP_ENTRIES", default=2000)
# Records evidence can be linked to, with the path from the record to its organizational unit
# ("self" for units; None for institution-level records, which need institution-wide authority).
# Linking requires `change` permission on the target *within that unit*. Types not listed here
# cannot be evidence targets.
EVIDENCE_LINK_TARGETS: dict[str, str | None] = {
    "organization.organizationalunit": "self",
    "organization.person": None,
    "curriculum.curriculumversion": "program__unit",
    "curriculum.course": "version__program__unit",
    "learning_outcomes.learningoutcome": "curriculum_version__program__unit",
    "learning_outcomes.outcomeassessment": "outcome__curriculum_version__program__unit",
    "evaluation_engine.evaluation": "subject_unit",
    "evaluation_engine.evaluationscore": "evaluation__subject_unit",
    "improvement_plans.improvementplan": "responsible_unit",
    "improvement_plans.improvementaction": "plan__responsible_unit",
    "quality_processes.qualityprocess": "responsible_unit",
    "quality_processes.requirement": "process__responsible_unit",
    "quality_processes.finding": "process__responsible_unit",
    "quality_processes.academicjudgment": "process__responsible_unit",
    "quality_processes.individualassessment": "process__responsible_unit",
    "quality_processes.processactivity": "process__responsible_unit",
    "governance.meeting": "committee__responsible_unit",
    "indicators.indicatordefinition": "responsible_unit",
    "indicators.indicatorobservation": "responsible_unit",
}
# Records a meeting decision may refer to, with the path to their organizational unit.
GOVERNANCE_DECISION_TARGETS: dict[str, str] = {
    "quality_processes.qualityprocess": "responsible_unit",
    "quality_processes.requirement": "process__responsible_unit",
    "quality_processes.academicjudgment": "process__responsible_unit",
    "quality_processes.deliberation": "process__responsible_unit",
    "quality_processes.finding": "process__responsible_unit",
    "evidence.evidencerequest": "responsible_unit",
    "improvement_plans.improvementplan": "responsible_unit",
    "improvement_plans.improvementaction": "plan__responsible_unit",
}
# Separation of duties: whoever uploaded a version cannot verify it (institutional decision).
EVIDENCE_SEPARATE_VERIFIER = env.bool("CURMAN_EVIDENCE_SEPARATE_VERIFIER", default=True)
PRIVATE_STORAGE_ROOT = Path(env("CURMAN_PRIVATE_STORAGE_ROOT", default=str(REPO_ROOT / "private")))

# Minimum verification level that regulatory content (versions, structure, source instruments,
# applicability rules) needs to be published or to decide applicability officially:
# "institutionally_validated" or "officially_verified". An institutional decision.
REGULATORY_MIN_VERIFICATION = env(
    "CURMAN_REGULATORY_MIN_VERIFICATION", default="institutionally_validated"
)
# Separation of duties for regulatory source documents: whoever uploaded a copy of an
# instrument's text cannot be the one who verifies it (institutional decision).
REGULATORY_SEPARATE_SOURCE_VERIFIER = env.bool(
    "CURMAN_REGULATORY_SEPARATE_SOURCE_VERIFIER", default=True
)

# Sessions end after this many seconds without activity (renewed on every request).
SESSION_COOKIE_AGE = env.int("CURMAN_SESSION_IDLE_SECONDS", default=2 * 60 * 60)
SESSION_SAVE_EVERY_REQUEST = True
# Sessions also end this many seconds after login, however active (absolute lifetime).
SESSION_ABSOLUTE_SECONDS = env.int("CURMAN_SESSION_ABSOLUTE_SECONDS", default=12 * 60 * 60)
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
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        "password_reset": "5/hour",
        # Provider tests and password confirmations on the authentication settings screen.
        "auth_config": "10/min",
    },
    # Proxies in front of Django that append to X-Forwarded-For (the bundled Nginx is one; add
    # one per institutional proxy). Throttles then key on the address the nearest trusted proxy
    # saw, so a client cannot get a fresh bucket by sending its own X-Forwarded-For.
    "NUM_PROXIES": env.int("CURMAN_NUM_PROXIES", default=1),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "CurMan API",
    "DESCRIPTION": "Academic quality-management platform API.",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "ViewTableStatusEnum": ["draft", "submitted", "approved"],
        "ViewAggregateFnEnum": ["avg", "count", "count_distinct", "max", "min", "sum"],
        "ViewColumnTypeEnum": ["text", "number", "date", "boolean"],
        "TableChartKindEnum": "apps.master_tables.models.ChartKind",
        "ReportBlockKindEnum": "apps.master_tables.models.BlockKind",
        "AccountStatusEnum": "apps.identity.models.AccountStatus",
        "FrameworkVersionStatusEnum": "apps.regulatory_framework.models.VersionStatus",
        "EvaluationModelStatusEnum": "apps.evaluation_engine.models.ModelStatus",
        "OpenClosedStatusEnum": "apps.evaluation_engine.models.EvaluationStatus",
        "CurriculumVersionStatusEnum": "apps.curriculum.models.VersionStatus",
        "ImprovementPlanStatusEnum": "apps.improvement_plans.models.PlanStatus",
        "ImprovementActionStatusEnum": "apps.improvement_plans.models.ActionStatus",
        "EvidenceVerificationStatusEnum": "apps.evidence.models.VerificationStatus",
        "RegulatoryVerificationStatusEnum": "apps.regulatory_framework.models.VerificationStatus",
        "QualityProcessStatusEnum": "apps.quality_processes.models.ProcessStatus",
        "QualityProcessKindEnum": "apps.quality_processes.models.ProcessKind",
        "QualityDecisionOutcomeEnum": "apps.quality_processes.models.DecisionOutcome",
        "QualitySubjectKindEnum": "apps.quality_processes.models.SubjectKind",
        "RegulatorySubjectKindEnum": "apps.regulatory_framework.models.SubjectKind",
        "IndicatorMeasurementTypeEnum": "apps.indicators.models.MeasurementType",
        "IndicatorFrequencyEnum": "apps.indicators.models.Frequency",
        "IndicatorDefinitionStatusEnum": "apps.indicators.models.DefinitionStatus",
        "ActivityStatusEnum": "apps.quality_processes.models.ActivityStatus",
        "ActivityKindEnum": "apps.quality_processes.models.ActivityKind",
        "AssessmentStatusEnum": "apps.quality_processes.models.AssessmentStatus",
        "ConsensusKindEnum": "apps.quality_processes.models.ConsensusKind",
        "DeliberationEntryKindEnum": "apps.quality_processes.models.EntryKind",
        "JudgmentStatusEnum": "apps.quality_processes.models.JudgmentStatus",
        "EvidenceRequestStatusEnum": "apps.evidence.models.RequestStatus",
        "AttendanceStatusEnum": "apps.governance.models.AttendanceStatus",
        "CommitmentStatusEnum": "apps.governance.models.CommitmentStatus",
        "MeetingDecisionKindEnum": "apps.governance.models.DecisionKind",
        "MeetingStatusEnum": "apps.governance.models.MeetingStatus",
        "MinutesStatusEnum": "apps.governance.models.MinutesStatus",
        "EmailDeliveryStatusEnum": "apps.notifications.models.DeliveryStatus",
        "NotificationKindEnum": "apps.notifications.models.NotificationKind",
        "DeliverableStatusEnum": "apps.improvement_plans.models.DeliverableStatus",
        "ObjectiveDirectionEnum": "apps.improvement_plans.models.Direction",
        "EffectivenessJudgmentEnum": "apps.improvement_plans.models.EffectivenessJudgment",
        "FollowUpDecisionEnum": "apps.improvement_plans.models.FollowUpDecision",
        "IndicatorDirectionEnum": "apps.indicators.models.Direction",
        "IndicatorImportStatusEnum": "apps.indicators.models.ImportStatus",
        "DataValidationDecisionEnum": "apps.indicators.models.ValidationDecision",
        "MasterTableColumnTypeEnum": "apps.master_tables.models.ColumnType",
        "MasterTableSnapshotStatusEnum": "apps.master_tables.models.SnapshotStatus",
    },
}

# CURMAN_LOG_FORMAT=json writes one JSON object per line (common/logging.py) for log collectors.
# With CURMAN_ADMINS (comma-separated e-mail addresses) and outgoing e-mail configured, every
# server error (HTTP 500) is also e-mailed to them, without the request body or credentials.
ADMINS = [address for address in env.list("CURMAN_ADMINS", default=[]) if address]
SERVER_EMAIL = env("CURMAN_EMAIL_FROM", default="curman@localhost")
_LOG_FORMAT = env("CURMAN_LOG_FORMAT", default="text")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s [%(request_id)s] %(name)s %(message)s"},
        "json": {"()": "common.logging.JsonFormatter"},
    },
    "filters": {
        "request_id": {"()": "common.request_context.RequestIdFilter"},
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if _LOG_FORMAT == "json" else "standard",
            "filters": ["request_id"],
        },
        "mail_admins": {
            "class": "django.utils.log.AdminEmailHandler",
            "level": "ERROR",
            "filters": ["require_debug_false"],
            # The plain-text report has the traceback and request path but no local variables,
            # which may hold passwords or personal data; the HTML one would add them.
            "include_html": False,
        },
    },
    "loggers": {
        "django.request": {
            "handlers": ["console", "mail_admins"],
            "level": "ERROR",
            "propagate": False,
        },
    },
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO")},
}


# Shared by all gunicorn workers (throttling, login lockout) without extra infrastructure.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "curman_cache",
    }
}

# Login lockout: after this many failed attempts for one username, refuse logins for the window.
LOGIN_FAILURE_LIMIT = env.int("CURMAN_LOGIN_FAILURE_LIMIT", default=5)
LOGIN_LOCKOUT_SECONDS = env.int("CURMAN_LOGIN_LOCKOUT_SECONDS", default=15 * 60)

# Public address of the site (password-reset links). The first origin if several are listed.
PUBLIC_ORIGIN = (
    env("CURMAN_PUBLIC_ORIGIN", default="http://localhost:5173").split(",")[0].strip().rstrip("/")
)

# Outgoing e-mail (password reset). Without CURMAN_EMAIL_HOST no e-mail is sent: in production
# password reset by e-mail is then disabled and administrators set passwords instead.
_EMAIL_HOST = env("CURMAN_EMAIL_HOST", default="")
DEFAULT_FROM_EMAIL = env("CURMAN_EMAIL_FROM", default="curman@localhost")
MAILERS = {
    "default": (
        {
            "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "OPTIONS": {
                "host": _EMAIL_HOST,
                "port": env.int("CURMAN_EMAIL_PORT", default=587),
                "username": env("CURMAN_EMAIL_USER", default=""),
                "password": env("CURMAN_EMAIL_PASSWORD", default=""),
                "use_tls": env.bool("CURMAN_EMAIL_USE_TLS", default=True),
                "timeout": 20,
            },
        }
        if _EMAIL_HOST
        else {"BACKEND": "common.mail.DisabledEmailBackend"}
    )
}
EMAIL_HOST_CONFIGURED = bool(_EMAIL_HOST)
PASSWORD_RESET_ENABLED = EMAIL_HOST_CONFIGURED
PASSWORD_RESET_TIMEOUT = 60 * 60
# Validity of the link sent to a new account to choose its password.
ACCOUNT_INVITATION_TIMEOUT = env.int("CURMAN_ACCOUNT_INVITATION_SECONDS", default=7 * 24 * 60 * 60)


# OpenID Connect sign-in (ADR 0003). CURMAN_OIDC_PROVIDERS lists provider codes; each is
# configured by CURMAN_OIDC_<CODE>_* variables (see .env.example and docs/SECURITY.md). Secrets
# stay in the environment: they are never stored in the database or sent to the browser.
def _oidc_providers() -> dict[str, dict[str, object]]:
    providers: dict[str, dict[str, object]] = {}
    for raw in env("CURMAN_OIDC_PROVIDERS", default="").split(","):
        code = raw.strip().lower()
        if not code:
            continue
        prefix = f"CURMAN_OIDC_{code.upper().replace('-', '_')}_"
        issuer = env(prefix + "ISSUER", default="").strip().rstrip("/")
        client_id = env(prefix + "CLIENT_ID", default="").strip()
        providers[code] = {
            "name": env(prefix + "NAME", default=code),
            "enabled": env.bool(prefix + "ENABLED", default=True),
            "issuer": issuer,
            "discovery_url": env(
                prefix + "DISCOVERY_URL", default=f"{issuer}/.well-known/openid-configuration"
            ),
            "client_id": client_id,
            "client_secret": env(prefix + "CLIENT_SECRET", default=""),
            "token_auth_method": env(prefix + "TOKEN_AUTH_METHOD", default="client_secret_basic"),
            "scopes": env(prefix + "SCOPES", default="openid email profile"),
            "audience": env(prefix + "AUDIENCE", default="") or client_id,
            "allowed_domains": [
                d.strip().lower()
                for d in env(prefix + "ALLOWED_DOMAINS", default="").split(",")
                if d.strip()
            ],
            "allow_superuser": env.bool(prefix + "ALLOW_SUPERUSER", default=False),
        }
    return providers


OIDC_PROVIDERS = _oidc_providers()
# Seconds a started sign-in may take before its state expires; HTTP timeout towards providers;
# largest discovery or key document accepted from a provider.
OIDC_STATE_SECONDS = 600
OIDC_HTTP_TIMEOUT = 10
OIDC_MAX_RESPONSE_BYTES = 512 * 1024

# Encryption of secrets stored in the database (ADR 0005), such as the client secrets of the
# identity providers configured in Administration > Authentication. Comma-separated keys of at
# least 32 random characters: the first encrypts, all decrypt (key rotation, see docs/SECURITY.md).
# Kept apart from DJANGO_SECRET_KEY so either can be rotated without the other.
SECRETS_KEYS = [k.strip() for k in env("CURMAN_SECRETS_KEY", default="").split(",") if k.strip()]
# Seconds an operator's password confirmation unlocks changes to the authentication settings.
AUTH_CONFIG_CONFIRM_SECONDS = 10 * 60
