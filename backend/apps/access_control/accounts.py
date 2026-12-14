"""Account workflows: sign-in eligibility and lockout, account lifecycle, activation links,
password change/reset and account administration (ADR 0003).

They live here, not in `identity`, because they need authorization, audit and the person an
account belongs to (all of which depend on `identity`); keeping them here keeps the module
dependency graph acyclic.
"""

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import AccountStatus, ExternalIdentityStatus, User
from apps.organization import selectors as org_selectors
from apps.organization import services as org_services
from apps.organization.models import Person

from .models import AccountActivation, ActivationPurpose, DeliveryStatus
from .services import require_institution_scope

__all__ = ["AccountStatus"]


class AccountLocked(Exception):
    """Too many failed logins for this username; retry after the lockout window."""


# --- Sign-in eligibility ---------------------------------------------------------------------


def can_sign_in(user: User) -> bool:
    """Only active accounts sign in, and, except for superusers, only while the person they
    belong to exists and is active. Used by the authentication backend for logins and for every
    request of an existing session, so a deactivated person is signed out at once."""
    if not user.is_active or user.account_status != AccountStatus.ACTIVE:
        return False
    if user.is_superuser:
        return True
    person = org_selectors.person_for_user(user)
    return person is not None and person.is_active


def _failure_key(username: str) -> str:
    return f"login-failures:{username.strip().lower()}"


def is_locked(username: str) -> bool:
    limit: int = settings.LOGIN_FAILURE_LIMIT
    return int(cache.get(_failure_key(username), 0)) >= limit


def authenticate_with_lockout(request: HttpRequest, username: str, password: str) -> User | None:
    """Authenticate, counting failures per username. Never records the password. Accounts that
    may not sign in (pending, suspended, deactivated, inactive person) fail like a wrong
    password, so the answer reveals nothing about the account."""
    username = username.strip()
    if "@" in username:
        username = username.lower()  # e-mail logins are case-insensitive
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
    audit.record(actor=user, action="login", entity=user, changes={"method": "password"})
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


# --- Password reset (stateless Django tokens, one hour) --------------------------------------


def request_password_reset(username: str) -> None:
    """Send a reset link to the account's e-mail. Silent for unknown accounts and for accounts
    that may not sign in, so the endpoint cannot be used to enumerate users."""
    if not settings.PASSWORD_RESET_ENABLED:
        raise PermissionDenied(_("Password reset by e-mail is not enabled."))
    username = username.strip()
    user = User.objects.filter(username__iexact=username).first()
    if user is None or not user.email or not user.has_usable_password() or not can_sign_in(user):
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    # In the fragment: never sent to the server, so never in access logs.
    link = f"{settings.PUBLIC_ORIGIN}/reset-password#uid={uid}&token={token}"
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


# --- Activation and e-mail verification links --------------------------------------------------


def activation_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_PATHS = {
    ActivationPurpose.ACTIVATION: "accept-invitation",
    ActivationPurpose.EMAIL_VERIFICATION: "verify-email",
}


def _deliver(user: User, purpose: str, link: str, days: int) -> str:
    if not settings.PASSWORD_RESET_ENABLED:
        return DeliveryStatus.NOT_CONFIGURED
    if purpose == ActivationPurpose.ACTIVATION:
        subject = _("Your CurMan account")
        message = _(
            "An account has been created for you in CurMan. Your username is %(username)s.\n\n"
            "Open this link within %(days)s days to activate it:\n%(link)s\n\n"
            "If you did not expect this message, ignore it."
        )
    else:
        subject = _("Confirm your e-mail address for CurMan")
        message = _(
            "Your e-mail address in CurMan is now this one; your username is %(username)s.\n\n"
            "Open this link within %(days)s days to confirm it:\n%(link)s\n\n"
            "If you did not expect this message, tell your institution's administrators."
        )
    try:
        send_mail(
            subject=subject,
            message=message % {"username": user.username, "link": link, "days": days},
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )
    except Exception:
        return DeliveryStatus.FAILED
    return DeliveryStatus.SENT


@transaction.atomic
def issue_activation(
    user: User, *, purpose: str, actor: User | None, deliver: bool = True
) -> tuple[AccountActivation, str]:
    """Creates a single-use link (revoking earlier unused ones of the same purpose) and e-mails
    it. Returns the record and the token; the token is stored only as a hash and must never be
    logged or returned by the API (the operator command prints it for manual delivery)."""
    if not user.email:
        raise ValidationError(_("The account has no e-mail address."))
    now = timezone.now()
    AccountActivation.objects.filter(
        user=user, purpose=purpose, used_at__isnull=True, revoked_at__isnull=True
    ).update(revoked_at=now)
    token = secrets.token_urlsafe(32)
    seconds = int(settings.ACCOUNT_INVITATION_TIMEOUT)
    link = f"{settings.PUBLIC_ORIGIN}/{_PATHS[ActivationPurpose(purpose)]}#token={token}"
    status = (
        _deliver(user, purpose, link, max(1, seconds // 86400))
        if deliver
        else DeliveryStatus.MANUAL
    )
    activation = AccountActivation.objects.create(
        user=user,
        purpose=purpose,
        token_hash=activation_hash(token),
        email=user.email,
        created_by=actor,
        expires_at=now + timedelta(seconds=seconds),
        delivery_status=status,
    )
    audit.record(
        actor=actor,
        action=f"account.{purpose}_issued",
        entity=user,
        changes={"delivery_status": status, "expires_at": activation.expires_at.isoformat()},
    )
    return activation, token


def activation_links() -> QuerySet[AccountActivation]:
    return AccountActivation.objects.filter(purpose=ActivationPurpose.ACTIVATION)


def latest_activation(user: User) -> AccountActivation | None:
    return activation_links().filter(user=user).order_by("-created_at").first()


def _consume(token: str, purpose: str) -> AccountActivation:
    if not token or len(token) > 200:
        raise ValidationError({"token": _("The link is invalid or has expired.")})
    return _consume_hash(activation_hash(token), purpose)


def _consume_hash(token_hash: str, purpose: str) -> AccountActivation:
    invalid = ValidationError({"token": _("The link is invalid or has expired.")})
    activation = (
        AccountActivation.objects.select_for_update()
        .select_related("user")
        .filter(token_hash=token_hash, purpose=purpose)
        .first()
    )
    if activation is None or not activation.is_usable:
        raise invalid
    activation.used_at = timezone.now()
    activation.save(update_fields=["used_at"])
    return activation


def check_activation(token: str) -> AccountActivation:
    """The usable activation link for `token` (without consuming it), or a validation error."""
    activation = (
        AccountActivation.objects.select_related("user")
        .filter(token_hash=activation_hash(token or ""), purpose=ActivationPurpose.ACTIVATION)
        .first()
    )
    if (
        activation is None
        or not activation.is_usable
        or activation.user.account_status != AccountStatus.PENDING
    ):
        raise ValidationError({"token": _("The link is invalid or has expired.")})
    return activation


def _activate(user: User, activation: AccountActivation) -> None:
    user.account_status = AccountStatus.ACTIVE
    user.save(update_fields=["account_status"])
    person = org_selectors.person_for_user(user)
    if person is not None:
        # Receiving the link proves control of the address it was sent to.
        org_services.mark_email_verified(person_id=person.pk, email=activation.email)
    audit.record(
        actor=None,
        action="account.activated",
        entity=user,
        changes={"account_status": [AccountStatus.PENDING, AccountStatus.ACTIVE]},
    )


@transaction.atomic
def accept_invitation(token: str, new_password: str) -> User:
    """The owner of a pending account activates it by choosing a password."""
    activation = _consume(token, ActivationPurpose.ACTIVATION)
    user = User.objects.select_for_update().get(pk=activation.user_id)
    if user.account_status != AccountStatus.PENDING:
        raise ValidationError({"token": _("The link is invalid or has expired.")})
    _set_password(user, new_password)
    _activate(user, activation)
    return user


@transaction.atomic
def activate_with_identity_hash(token_hash: str, bind: Any) -> User:
    """Activation completed by signing in with an identity provider: `bind(user)` records the
    external identity (in the same transaction) and the account becomes active. The flow keeps
    only the link's hash in the session."""
    activation = _consume_hash(token_hash, ActivationPurpose.ACTIVATION)
    user = User.objects.select_for_update().get(pk=activation.user_id)
    if user.account_status != AccountStatus.PENDING:
        raise ValidationError({"token": _("The link is invalid or has expired.")})
    bind(user)
    _activate(user, activation)
    return user


@transaction.atomic
def verify_email(token: str) -> None:
    activation = _consume(token, ActivationPurpose.EMAIL_VERIFICATION)
    person = org_selectors.person_for_user(activation.user)
    if person is None or not org_services.mark_email_verified(
        person_id=person.pk, email=activation.email
    ):
        raise ValidationError({"token": _("The link is invalid or has expired.")})


# --- Account administration (institution-wide permission required) -----------------------------


def guard_target(actor: User, target: User) -> None:
    if target.is_superuser and not actor.is_superuser:
        raise PermissionDenied(_("Only a superuser can manage a superuser account."))


@transaction.atomic
def open_account(*, person: Person, language: str | None, actor: User) -> User:
    """Creates the pending account of `person` (username = their e-mail) and binds it to them.
    The account has no usable password; it is activated through an activation link."""
    require_institution_scope(actor, "identity.add_user")
    if not person.email:
        raise ValidationError({"email": _("An e-mail address is needed to create an account.")})
    if User.objects.filter(username__iexact=person.email).exists():
        raise ValidationError({"email": _("An account with this e-mail already exists.")})
    user = User(
        username=person.email,
        email=person.email,
        first_name=person.first_name,
        last_name=person.last_name,
        account_status=AccountStatus.PENDING,
    )
    if language:
        user.preferred_language = language
    user.set_unusable_password()
    user.full_clean(exclude=["password"])
    try:
        with transaction.atomic():
            user.save()
    except IntegrityError:
        raise ValidationError({"email": _("An account with this e-mail already exists.")}) from None
    audit.record(actor=actor, action="create", entity=user, changes=audit.snapshot(user))
    org_services.attach_account(person_id=person.pk, user_id=user.pk, actor=actor)
    return user


@transaction.atomic
def sync_from_person(*, user: User, person: Person, old_email: str, actor: User) -> bool:
    """Copies the person's names and e-mail to their account (the person is authoritative).
    The username follows the e-mail when it was the e-mail. Returns True if the e-mail changed.
    External identities are untouched: they are keyed by issuer and subject."""
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user.pk)
    guard_target(actor, user)
    before = audit.snapshot(user)
    user.first_name, user.last_name, user.email = person.first_name, person.last_name, person.email
    email_changed = person.email != old_email
    if email_changed and user.username.lower() == old_email.lower():
        if User.objects.filter(username__iexact=person.email).exclude(pk=user.pk).exists():
            raise ValidationError({"email": _("An account with this e-mail already exists.")})
        user.username = person.email
    user.full_clean(exclude=["password"])
    user.save()
    changes = audit.diff(before, audit.snapshot(user))
    if changes:
        audit.record(actor=actor, action="update", entity=user, changes=changes)
    return email_changed


# Lifecycle transitions: action -> (allowed current statuses, resulting status).
_TRANSITIONS: dict[str, tuple[set[str], str]] = {
    "activate": ({AccountStatus.PENDING}, AccountStatus.ACTIVE),
    "suspend": ({AccountStatus.PENDING, AccountStatus.ACTIVE}, AccountStatus.SUSPENDED),
    "deactivate": (
        {AccountStatus.PENDING, AccountStatus.ACTIVE, AccountStatus.SUSPENDED},
        AccountStatus.DEACTIVATED,
    ),
    "reactivate": ({AccountStatus.SUSPENDED, AccountStatus.DEACTIVATED}, AccountStatus.ACTIVE),
}
REASON_REQUIRED = {"suspend", "deactivate"}


def _has_credential(user: User) -> bool:
    return (
        user.has_usable_password()
        or user.external_identities.filter(status=ExternalIdentityStatus.ACTIVE).exists()
    )


@transaction.atomic
def change_status(*, user: User, action: str, actor: User, reason: str = "") -> User:
    """Administrative lifecycle change, with its reason in the audit trail. Activating or
    reactivating an account that has no way to sign in yet (no password, no external identity)
    leaves it pending until its owner completes activation."""
    require_institution_scope(actor, "identity.change_user")
    if action not in _TRANSITIONS:
        raise ValidationError(_("Unknown account operation."))
    user = User.objects.select_for_update().get(pk=user.pk)
    guard_target(actor, user)
    if user.pk == actor.pk:
        raise ValidationError(_("You cannot change the status of your own account."))
    reason = reason.strip()
    if action in REASON_REQUIRED and not reason:
        raise ValidationError({"reason": _("Give the reason for this change.")})
    allowed, target = _TRANSITIONS[action]
    if user.account_status not in allowed:
        raise ValidationError(_("This operation is not available for the account's status."))
    if target == AccountStatus.ACTIVE and not _has_credential(user):
        if action == "activate":
            raise ValidationError(
                _(
                    "The account has no password or institutional identity yet. Send the "
                    "activation link, or set a password first."
                )
            )
        target = AccountStatus.PENDING
    previous = user.account_status
    user.account_status = target
    user.save(update_fields=["account_status"])
    audit.record(
        actor=actor,
        action=f"account.{action}",
        entity=user,
        changes={"account_status": [previous, target]},
        context=reason,
    )
    return user


@transaction.atomic
def admin_set_password(*, user: User, password: str, actor: User) -> None:
    """Assistance when e-mail is unavailable. The account still needs an explicit activation."""
    require_institution_scope(actor, "identity.change_user")
    user = User.objects.select_for_update().get(pk=user.pk)
    guard_target(actor, user)
    if user.account_status in (AccountStatus.SUSPENDED, AccountStatus.DEACTIVATED):
        raise ValidationError(_("Reactivate the account first."))
    _set_password(user, password)
    audit.record(actor=actor, action="password_set_by_admin", entity=user)


def resend_activation(*, user: User, actor: User) -> AccountActivation:
    require_institution_scope(actor, "identity.change_user")
    guard_target(actor, user)
    if user.account_status != AccountStatus.PENDING:
        raise ValidationError(_("Only pending accounts can be sent an activation link."))
    activation, _token = issue_activation(user, purpose=ActivationPurpose.ACTIVATION, actor=actor)
    return activation
