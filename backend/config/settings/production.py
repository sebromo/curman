"""Production settings. Insecure or missing configuration prevents startup."""

import re

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

from .base import *  # noqa: F403
from .base import (
    DATABASES,
    MIDDLEWARE,
    OIDC_PROVIDERS,
    PASSWORD_RESET_ENABLED,
    PUBLIC_ORIGIN,
    SECRETS_KEYS,
    env,
)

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
# Django serves only the API (JSON) and file downloads in production; the SPA gets its own policy
# from Nginx. Nothing Django returns needs to run scripts, load resources or be framed.
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "base-uri": [CSP.NONE],
    "form-action": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
}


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
    for code, provider in OIDC_PROVIDERS.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", code):
            errors.append(f"OIDC provider code {code!r} must use lower-case letters, digits, '-'.")
        if not provider["enabled"]:
            continue
        if not str(provider["issuer"]).startswith("https://"):
            errors.append(f"CURMAN_OIDC_{code.upper()}_ISSUER must be an https:// URL.")
        if not provider["client_id"]:
            errors.append(f"CURMAN_OIDC_{code.upper()}_CLIENT_ID must be set.")
        if provider["token_auth_method"] not in ("client_secret_basic", "client_secret_post"):
            errors.append(
                f"CURMAN_OIDC_{code.upper()}_TOKEN_AUTH_METHOD must be client_secret_basic or "
                "client_secret_post."
            )
        if not provider["client_secret"]:
            errors.append(f"CURMAN_OIDC_{code.upper()}_CLIENT_SECRET must be set.")
        if not ALLOW_INSECURE_HTTP and not PUBLIC_ORIGIN.startswith("https://"):
            errors.append("CURMAN_PUBLIC_ORIGIN must be an https:// origin (OIDC redirect URI).")
    for index, key in enumerate(SECRETS_KEYS, start=1):
        if len(key) < 32 or key.startswith("insecure"):
            errors.append(f"CURMAN_SECRETS_KEY key #{index} must be at least 32 random characters.")
    if errors:
        raise ImproperlyConfigured("Invalid production configuration:\n- " + "\n- ".join(errors))


_validate_production_settings()
