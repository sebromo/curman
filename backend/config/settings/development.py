from .base import *  # noqa: F403
from .base import EMAIL_HOST_CONFIGURED, env

DEBUG = True
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-development-only-key-do-not-use")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=["http://localhost:5173"])

# Development: reset e-mails are printed to the console.
if not EMAIL_HOST_CONFIGURED:
    MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
    PASSWORD_RESET_ENABLED = True
