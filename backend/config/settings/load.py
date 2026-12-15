"""Settings for load tests (scripts/load-stack.sh, scripts/load-test.py).

Production settings (DEBUG off, the same middleware and database settings) against a disposable
database whose name must end in ``_load``: the stack script drops and recreates it. Only the login
throttle is raised, because every virtual user signs in from the same address.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import DATABASES, REST_FRAMEWORK
from .production import *  # noqa: F403

if not str(DATABASES["default"]["NAME"]).endswith("_load"):
    raise ImproperlyConfigured("Load-test settings need CURMAN_DB_NAME ending in '_load'.")

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {"login": "10000/min", "password_reset": "5/hour"},
}
