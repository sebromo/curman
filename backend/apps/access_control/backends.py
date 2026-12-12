from typing import Any

from django.contrib.auth.backends import BaseBackend
from django.http import HttpRequest

from .services import has_permission


class RoleBackend(BaseBackend):
    """Lets `user.has_perm()` honor role assignments (global check; scope-aware checks use
    `access_control.services.has_permission(user, perm, unit)`)."""

    def authenticate(self, request: HttpRequest | None, **kwargs: Any) -> None:
        return None

    def has_perm(self, user_obj: Any, perm: str, obj: Any = None) -> bool:
        return has_permission(user_obj, perm)
