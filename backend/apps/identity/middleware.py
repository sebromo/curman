import logging
import time
from collections.abc import Callable

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse
from django.utils import translation

from .models import User

logger = logging.getLogger(__name__)

# Session key holding when the user authenticated (seconds since the epoch).
AUTHENTICATED_AT = "curman_authenticated_at"


def mark_authenticated(request: HttpRequest) -> None:
    """Starts the absolute lifetime of the session. Call right after a successful login()."""
    request.session[AUTHENTICATED_AT] = int(time.time())


class AbsoluteSessionLifetimeMiddleware:
    """Ends a session a fixed time after authentication, however active it has been.

    Complements the idle timeout (``SESSION_COOKIE_AGE``, renewed on every request). The start
    time is set at login and kept across key rotation (password change), so neither activity nor
    renewal extends it. A session authenticated elsewhere (e.g. the Django admin login) starts
    its clock the first time it is seen here.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            started = request.session.get(AUTHENTICATED_AT)
            if not isinstance(started, int):
                mark_authenticated(request)
            elif time.time() - started > settings.SESSION_ABSOLUTE_SECONDS:
                logger.info("Session ended: absolute lifetime exceeded (user id %s)", user.pk)
                logout(request)
        return self.get_response(request)


class UserLanguageMiddleware:
    """Authenticated users get their stored language; others keep the Accept-Language result."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if isinstance(user, User) and user.is_authenticated:
            translation.activate(user.preferred_language)
            request.LANGUAGE_CODE = user.preferred_language
        return self.get_response(request)
