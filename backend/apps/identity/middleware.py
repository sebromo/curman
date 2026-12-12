from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.utils import translation

from .models import User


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
