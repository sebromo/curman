from typing import Any

from django.contrib.auth.backends import BaseBackend, ModelBackend
from django.http import HttpRequest

from apps.identity.models import User

from .services import has_permission


class RoleBackend(BaseBackend):
    """Lets `user.has_perm()` honor role assignments (global check; scope-aware checks use
    `access_control.services.has_permission(user, perm, unit)`)."""

    def authenticate(self, request: HttpRequest | None, **kwargs: Any) -> None:
        return None

    def has_perm(self, user_obj: Any, perm: str, obj: Any = None) -> bool:
        return has_permission(user_obj, perm)


class AccountBackend(ModelBackend):
    """Django's username/password backend with CurMan's sign-in rules (ADR 0003): only active
    accounts whose person is active (superusers excepted). Django also applies this check to
    every request of an existing session, so suspending an account or deactivating a person
    signs them out immediately."""

    def user_can_authenticate(self, user: Any) -> bool:
        from .accounts import can_sign_in

        return isinstance(user, User) and can_sign_in(user)
