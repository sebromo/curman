"""Production settings. Insecure or missing configuration prevents startup."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import DATABASES, MIDDLEWARE, PASSWORD_RESET_ENABLED, PUBLIC_ORIGIN, env

DEBUG = False

# Serves the collected static files (Django admin) from the application process.
MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# Plain HTTP is only acceptable for a local trial of the Docker deployment.
ALLOW_INSECURE_HTTP = env.bool("CURMAN_ALLOW_INSECURE_HTTP", default=False)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

if not ALLOW_INSECURE_HTTP:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^api/health/"]
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"


def _validate_production_settings() -> None:
    errors: list[str] = []
    if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("insecure"):
        errors.append("DJANGO_SECRET_KEY must be set to a random value of at least 50 characters.")
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        errors.append("DJANGO_ALLOWED_HOSTS must list explicit host names (no wildcard).")
    if not CSRF_TRUSTED_ORIGINS:
        errors.append("DJANGO_CSRF_TRUSTED_ORIGINS must list the public origin(s) of the site.")
    if not DATABASES["default"]["PASSWORD"]:
        errors.append("CURMAN_DB_PASSWORD must be set.")
    if (
        PASSWORD_RESET_ENABLED
        and not ALLOW_INSECURE_HTTP
        and not PUBLIC_ORIGIN.startswith("https://")
    ):
        errors.append("CURMAN_PUBLIC_ORIGIN must be an https:// origin (password-reset links).")
    if errors:
        raise ImproperlyConfigured("Invalid production configuration:\n- " + "\n- ".join(errors))


_validate_production_settings()
