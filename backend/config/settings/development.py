from .base import *  # noqa: F403
from .base import EMAIL_HOST_CONFIGURED, INSTALLED_APPS, MIDDLEWARE, TEMPLATES, env

DEBUG = True
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-development-only-key-do-not-use")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=["http://localhost:5173"])

# Development: reset e-mails are printed to the console.
if not EMAIL_HOST_CONFIGURED:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
    PASSWORD_RESET_ENABLED = True

# The threaded development server starts a thread per request; with persistent connections each
# thread keeps its own idle connection open until PostgreSQL runs out of slots ("too many
# clients"). Close connections after every request in development.
DATABASES["default"]["CONN_MAX_AGE"] = 0  # noqa: F405

# The Django admin is a development tool only (its login bypasses the API's lockout and
# throttles). It needs the messages framework, which the JSON API itself never uses, so both
# exist only here, never in production.
INSTALLED_APPS = ["django.contrib.admin", *INSTALLED_APPS, "django.contrib.messages"]
MIDDLEWARE = [*MIDDLEWARE, "django.contrib.messages.middleware.MessageMiddleware"]
TEMPLATES = [
    {
        **TEMPLATES[0],
        "OPTIONS": {
            "context_processors": [
                *TEMPLATES[0]["OPTIONS"]["context_processors"],  # type: ignore[index]
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
