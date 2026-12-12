"""Account workflows: authentication with lockout, password change/reset, user administration.

They live here, not in `identity`, because they need authorization and audit (both of which
depend on `identity`); keeping them here keeps the module dependency graph acyclic.
"""

from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpRequest
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User

from .services import require_institution_scope

EDITABLE_FIELDS = ("first_name", "last_name", "email", "preferred_language")


class AccountLocked(Exception):
    """Too many failed logins for this username; retry after the lockout window."""


def _failure_key(username: str) -> str:
    return f"login-failures:{username.strip().lower()}"


def is_locked(username: str) -> bool:
    limit: int = settings.LOGIN_FAILURE_LIMIT
    return int(cache.get(_failure_key(username), 0)) >= limit


def authenticate_with_lockout(request: HttpRequest, username: str, password: str) -> User | None:
    """Authenticate, counting failures per username. Never records the password."""
    if is_locked(username):
        audit.record(
            actor=None,
            action="login_locked",
            entity_type="identity.user",
            entity_label=username[:150],
        )
        raise AccountLocked
    user = authenticate(request, username=username, password=password)
    key = _failure_key(username)
    if not isinstance(user, User):
        failures = int(cache.get(key, 0)) + 1
        cache.set(key, failures, settings.LOGIN_LOCKOUT_SECONDS)
        audit.record(
            actor=None,
            action="login_failed",
            entity_type="identity.user",
            entity_label=username[:150],
            changes={"consecutive_failures": failures},
        )
        return None
    cache.delete(key)
    audit.record(actor=user, action="login", entity=user)
    return user


def _set_password(user: User, password: str) -> None:
    validate_password(password, user)
    user.set_password(password)
    user.save(update_fields=["password"])
    cache.delete(_failure_key(user.username))


@transaction.atomic
def change_password(user: User, current_password: str, new_password: str) -> None:
    if not user.check_password(current_password):
        raise ValidationError({"current_password": _("The current password is incorrect.")})
    _set_password(user, new_password)
    audit.record(actor=user, action="password_change", entity=user)


def request_password_reset(username: str) -> None:
    """Send a reset link to the account's e-mail. Silent for unknown, inactive or e-mail-less
    accounts so the endpoint cannot be used to enumerate users."""
    if not settings.PASSWORD_RESET_ENABLED:
        raise PermissionDenied(_("Password reset by e-mail is not enabled."))
    user = User.objects.filter(username=username.strip(), is_active=True).first()
    if user is None or not user.email or not user.has_usable_password():
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"{settings.PUBLIC_ORIGIN}/reset-password?uid={uid}&token={token}"
    send_mail(
        subject=_("CurMan password reset"),
        message=_(
            "A password reset was requested for your CurMan account %(username)s.\n\n"
            "Open this link within one hour to choose a new password:\n%(link)s\n\n"
            "If you did not request it, ignore this message."
        )
        % {"username": user.username, "link": link},
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    )
    audit.record(actor=None, action="password_reset_requested", entity=user)


@transaction.atomic
def confirm_password_reset(uid: str, token: str, new_password: str) -> User:
    invalid = ValidationError({"token": _("The reset link is invalid or has expired.")})
    try:
        pk = int(force_str(urlsafe_base64_decode(uid)))
    except ValueError, TypeError, OverflowError:
        raise invalid from None
    user = User.objects.select_for_update().filter(pk=pk, is_active=True).first()
    if user is None or not default_token_generator.check_token(user, token):
        raise invalid
    _set_password(user, new_password)
    audit.record(actor=None, action="password_reset", entity=user)
    return user


# --- User administration (institution-wide permission required) ---------------------------


def _guard_target(actor: User, target: User) -> None:
    if target.is_superuser and not actor.is_superuser:
        raise PermissionDenied(_("Only a superuser can manage a superuser account."))


@transaction.atomic
def create_user(*, data: dict[str, Any], password: str | None, actor: User) -> User:
    require_institution_scope(actor, "identity.add_user")
    username = data["username"].strip()
    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError({"username": _("A user with that username already exists.")})
    user = User(username=username, **{k: data[k] for k in EDITABLE_FIELDS if k in data})
    if password:
        validate_password(password, user)
        user.set_password(password)
    else:
        user.set_unusable_password()
    user.full_clean(exclude=["password"])
    user.save()
    audit.record(actor=actor, action="create", entity=user, changes=audit.snapshot(user))
    return user


@transaction.atomic
def update_user(*, user: User, data: dict[str, Any], actor: User) -> User:
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user.pk)
    _guard_target(actor, user)
    before = audit.snapshot(user)
    for field in EDITABLE_FIELDS:
        if field in data:
            setattr(user, field, data[field])
    user.full_clean(exclude=["password"])
    user.save()
    audit.record(
        actor=actor, action="update", entity=user, changes=audit.diff(before, audit.snapshot(user))
    )
    return user


@transaction.atomic
def set_active(*, user: User, active: bool, actor: User) -> User:
    """Deactivation keeps the account and its history; it blocks login and every permission."""
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user.pk)
    _guard_target(actor, user)
    if not active and user.pk == actor.pk:
        raise ValidationError(_("You cannot deactivate your own account."))
    if user.is_active != active:
        user.is_active = active
        user.save(update_fields=["is_active"])
        audit.record(actor=actor, action="activate" if active else "deactivate", entity=user)
    return user


@transaction.atomic
def admin_set_password(*, user: User, password: str, actor: User) -> None:
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user.pk)
    _guard_target(actor, user)
    _set_password(user, password)
    audit.record(actor=actor, action="password_set_by_admin", entity=user)
