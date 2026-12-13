"""Settings for browser end-to-end tests (frontend/e2e, scripts/e2e-stack.sh).

Development settings against a dedicated, disposable database. The database name must end in
``_e2e``: the stack script drops and recreates it, so it can never be a real one.
"""

from django.core.exceptions import ImproperlyConfigured

from .development import *  # noqa: F403
from .development import DATABASES, REST_FRAMEWORK

if not str(DATABASES["default"]["NAME"]).endswith("_e2e"):
    raise ImproperlyConfigured("End-to-end settings need CURMAN_DB_NAME ending in '_e2e'.")

# Every spec signs in its own users; keep the per-client login throttle out of the way. The
# per-username lockout still applies and is exercised by a spec.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {"login": "1000/min", "password_reset": "1000/min"},
}
CSRF_TRUSTED_ORIGINS = ["http://localhost:5174", "http://127.0.0.1:5174"]
