"""Authentication settings managed by the operator (ADR 0005): OpenID Connect providers stored in
the database, their encrypted client secrets, tests and the audit of every change.

Only active superusers (the operator who installed CurMan, or others they created with
`createsuperuser`) may read or change these settings. Every change also needs a recent password
confirmation in the same session. Local password sign-in is not configurable here at all, so no
change on this screen can lock the operator out."""

import re
import time
from typing import Any

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import ExternalIdentity, User

from . import oidc, provider_checks, secret_store
from .models import IdentityProvider, ProviderCheck, ProviderCheckKind, TokenAuthMethod

CONFIRM_SESSION_KEY = "curman_auth_config_confirmed_at"
_CODE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_DOMAIN = re.compile(r"(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
# Settings the discovery test depends on: changing one invalidates the last successful test.
_TESTED_FIELDS = ("issuer", "discovery_url", "client_id", "token_auth_method", "scopes")
_EDITABLE = (
    "name",
    "issuer",
    "discovery_url",
    "client_id",
    "token_auth_method",
    "scopes",
    "audience",
    "allowed_domains",
    "allow_superuser",
)
_MAX_SECRET = 2000


# --- Authorization ------------------------------------------------------------------------------


def is_operator(user: Any) -> bool:
    return bool(getattr(user, "is_authenticated", False) and user.is_active and user.is_superuser)


def require_operator(user: Any) -> None:
    if not is_operator(user):
        raise PermissionDenied(_("Only a superuser can manage the authentication settings."))


def confirmed_until(request: HttpRequest) -> float | None:
    at = request.session.get(CONFIRM_SESSION_KEY)
    if not isinstance(at, int | float):
        return None
    until = float(at) + settings.AUTH_CONFIG_CONFIRM_SECONDS
    return until if until > time.time() else None


def require_confirmation(request: HttpRequest) -> None:
    require_operator(request.user)
    if confirmed_until(request) is None:
        raise PermissionDenied(_("Confirm your password to change the authentication settings."))


def confirm_password(request: HttpRequest, password: str) -> float:
    """Unlocks changes for a few minutes after the operator types their password again."""
    user = request.user
    require_operator(user)
    assert isinstance(user, User)  # noqa: S101
    if not user.has_usable_password() or not user.check_password(password):
        audit.record(actor=user, action="auth_config.confirm_failed", entity=user)
        raise ValidationError({"password": _("The password is not correct.")})
    now = time.time()
    request.session[CONFIRM_SESSION_KEY] = now
    return now + settings.AUTH_CONFIG_CONFIRM_SECONDS


# --- Validation ---------------------------------------------------------------------------------


def _clean_url(value: Any, field: str, *, required: bool) -> str:
    url = str(value or "").strip()
    if not url:
        if required:
            raise ValidationError({field: _("This field is required.")})
        return ""
    if len(url) > 500 or not oidc.is_secure_url(url) or any(c.isspace() for c in url):
        raise ValidationError({field: _("Give an https:// address.")})
    return url


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    """Normalized values of the editable fields present in `data`."""
    cleaned: dict[str, Any] = {}
    if "name" in data:
        name = str(data["name"] or "").strip()
        if not name or len(name) > 120:
            raise ValidationError({"name": _("Give a name of up to 120 characters.")})
        cleaned["name"] = name
    if "issuer" in data:
        # Kept exactly as entered (trailing slash included): it must equal the discovery
        # document's issuer character for character.
        cleaned["issuer"] = _clean_url(data["issuer"], "issuer", required=True)
    if "discovery_url" in data:
        cleaned["discovery_url"] = _clean_url(
            data["discovery_url"], "discovery_url", required=False
        )
    if "client_id" in data:
        client_id = str(data["client_id"] or "").strip()
        if not client_id or len(client_id) > 255:
            raise ValidationError({"client_id": _("Give the client ID issued by the provider.")})
        cleaned["client_id"] = client_id
    if "token_auth_method" in data:
        if data["token_auth_method"] not in TokenAuthMethod.values:
            raise ValidationError({"token_auth_method": _("Choose a supported method.")})
        cleaned["token_auth_method"] = data["token_auth_method"]
    if "scopes" in data:
        scopes = " ".join(dict.fromkeys(str(data["scopes"] or "").split()))
        if "openid" not in scopes.split() or len(scopes) > 500:
            raise ValidationError({"scopes": _("The scopes must include openid.")})
        cleaned["scopes"] = scopes
    if "audience" in data:
        audience = str(data["audience"] or "").strip()
        if len(audience) > 255:
            raise ValidationError({"audience": _("Give at most 255 characters.")})
        cleaned["audience"] = audience
    if "allowed_domains" in data:
        raw = data["allowed_domains"] or []
        if not isinstance(raw, list):
            raise ValidationError({"allowed_domains": _("Give a list of e-mail domains.")})
        domains = list(dict.fromkeys(str(d).strip().lower() for d in raw if str(d).strip()))
        if len(domains) > 50 or any(not _DOMAIN.fullmatch(d) for d in domains):
            raise ValidationError(
                {"allowed_domains": _("Give e-mail domains such as example.edu.")}
            )
        cleaned["allowed_domains"] = domains
    if "allow_superuser" in data:
        cleaned["allow_superuser"] = bool(data["allow_superuser"])
    return cleaned


def _encrypt_secret(value: Any) -> str:
    secret = str(value or "")
    if not secret.strip() or len(secret) > _MAX_SECRET:
        raise ValidationError(
            {"client_secret": _("Give the client secret issued by the provider.")}
        )
    if not secret_store.is_configured():
        raise ValidationError(
            {
                "client_secret": _(
                    "Secrets cannot be stored: the operator must set CURMAN_SECRETS_KEY first."
                )
            }
        )
    return secret_store.encrypt(secret.strip())


def _record_change(
    actor: User, action: str, provider: IdentityProvider, changes: dict[str, Any]
) -> None:
    audit.record(actor=actor, action=action, entity=provider, changes=changes)


def _record_check(actor: User, code: str, kind: str, results: list[dict[str, str]]) -> bool:
    ok = provider_checks.passed(results)
    ProviderCheck.objects.create(
        provider_code=code, kind=kind, ok=ok, results=results, run_by=actor
    )
    audit.record(
        actor=actor,
        action=f"auth_config.provider_test_{kind}",
        entity_type="access_control.identityprovider",
        entity_label=code,
        changes={"ok": ok},
    )
    return ok


# --- Providers ------------------------------------------------------------------------------------


@transaction.atomic
def create_provider(request: HttpRequest, data: dict[str, Any]) -> IdentityProvider:
    """Registers a provider, disabled until it passes a discovery test."""
    require_confirmation(request)
    actor = request.user
    assert isinstance(actor, User)  # noqa: S101
    code = str(data.get("code") or "").strip().lower()
    if not _CODE.fullmatch(code):
        raise ValidationError({"code": _("Use up to 40 lower-case letters, digits and hyphens.")})
    if code in settings.OIDC_PROVIDERS or IdentityProvider.objects.filter(code=code).exists():
        raise ValidationError({"code": _("A provider with this code already exists.")})
    for required in ("name", "issuer", "client_id"):
        data.setdefault(required, "")
    cleaned = _clean(data)
    provider = IdentityProvider(code=code, created_by=actor, updated_by=actor, **cleaned)
    if data.get("client_secret"):
        provider.client_secret_encrypted = _encrypt_secret(data["client_secret"])
        provider.secret_set_at = timezone.now()
    provider.save()
    _record_change(
        actor,
        "auth_config.provider_create",
        provider,
        {**audit.snapshot(provider), "secret": "set" if provider.secret_set_at else "none"},
    )
    return provider


def _get(code: str, *, lock: bool = False) -> IdentityProvider:
    if code in settings.OIDC_PROVIDERS:
        raise ValidationError(
            _("This provider is configured by environment variables; change it there.")
        )
    queryset = IdentityProvider.objects.select_for_update() if lock else IdentityProvider.objects
    try:
        return queryset.get(code=code)
    except IdentityProvider.DoesNotExist:
        raise ValidationError(_("This provider does not exist.")) from None


def _locked(code: str) -> IdentityProvider:
    return _get(code, lock=True)


def update_provider(request: HttpRequest, code: str, data: dict[str, Any]) -> IdentityProvider:
    """Changes a provider's settings; a non-empty `client_secret` replaces the stored one.

    Changing what the discovery test depends on clears its last success. On an enabled provider
    the new settings are tested first and refused if they fail, so an edit cannot break sign-in
    for everyone who uses the provider."""
    require_confirmation(request)
    actor = request.user
    assert isinstance(actor, User)  # noqa: S101
    data = {k: v for k, v in data.items() if k in (*_EDITABLE, "client_secret")}
    current = _get(code)
    cleaned = _clean(data)
    new_secret = _encrypt_secret(data["client_secret"]) if data.get("client_secret") else None
    retested = new_secret is not None or any(
        f in cleaned and cleaned[f] != getattr(current, f) for f in _TESTED_FIELDS
    )
    results: list[dict[str, str]] | None = None
    if retested and current.enabled:
        candidate = IdentityProvider(**{**_fields(current), **cleaned})
        candidate.client_secret_encrypted = new_secret or current.client_secret_encrypted
        results = provider_checks.discovery_checks(oidc.from_record(candidate))
        if not _record_check(actor, code, ProviderCheckKind.DISCOVERY, results):
            raise ValidationError(
                {
                    "detail": _(
                        "The new settings failed the discovery test, so they were not saved. "
                        "The provider keeps working with its previous settings."
                    ),
                    "checks": [
                        f"{r['check']}: {r['outcome']}" for r in results if r["outcome"] == "fail"
                    ],
                }
            )
    with transaction.atomic():
        provider = _locked(code)
        before = audit.snapshot(provider)
        for name, value in cleaned.items():
            setattr(provider, name, value)
        if new_secret is not None:
            provider.client_secret_encrypted = new_secret
            provider.secret_set_at = timezone.now()
        if retested:
            provider.validated_at = timezone.now() if results is not None else None
            provider.sign_in_tested_at = None
        provider.updated_by = actor
        provider.save()
        changes: dict[str, Any] = audit.diff(before, audit.snapshot(provider))
        changes.pop("updated_by_id", None)
        if new_secret is not None:
            changes["secret"] = "replaced"  # noqa: S105 — an outcome, not a value
        if changes:
            _record_change(actor, "auth_config.provider_update", provider, changes)
    oidc.forget(code)
    return provider


def _fields(provider: IdentityProvider) -> dict[str, Any]:
    return {
        f.attname: getattr(provider, f.attname)
        for f in provider._meta.concrete_fields
        if f.attname != "id"
    }


@transaction.atomic
def set_enabled(request: HttpRequest, code: str, enabled: bool) -> IdentityProvider:
    require_confirmation(request)
    actor = request.user
    assert isinstance(actor, User)  # noqa: S101
    provider = _locked(code)
    if provider.enabled == enabled:
        return provider
    if enabled:
        if not provider.client_secret_encrypted:
            raise ValidationError(_("Enter the client secret before enabling the provider."))
        if provider.validated_at is None:
            raise ValidationError(
                _("Run a successful discovery test of the current settings before enabling it.")
            )
    provider.enabled, provider.updated_by = enabled, actor
    provider.save(update_fields=["enabled", "updated_by", "updated_at"])
    _record_change(
        actor,
        "auth_config.provider_enable" if enabled else "auth_config.provider_disable",
        provider,
        {"enabled": [not enabled, enabled]},
    )
    oidc.forget(code)
    return provider


def linked_identities(code: str) -> int:
    return ExternalIdentity.objects.filter(provider=code, status="active").count()


@transaction.atomic
def delete_provider(request: HttpRequest, code: str) -> None:
    """Removes a provider that was never used. One with bound identities (even revoked) is kept
    for their history: disable it instead."""
    require_confirmation(request)
    actor = request.user
    assert isinstance(actor, User)  # noqa: S101
    provider = _locked(code)
    if provider.enabled:
        raise ValidationError(_("Disable the provider before deleting it."))
    if ExternalIdentity.objects.filter(provider=code).exists():
        raise ValidationError(
            _("Accounts have been linked to this provider; disable it instead of deleting it.")
        )
    _record_change(actor, "auth_config.provider_delete", provider, audit.snapshot(provider))
    provider.delete()
    oidc.forget(code)


# --- Tests ---------------------------------------------------------------------------------------


def run_discovery_test(user: User, code: str) -> tuple[bool, list[dict[str, str]]]:
    """Tests a provider's discovery, keys and callback. A pass marks the current settings of a
    stored provider as validated, which allows enabling it."""
    require_operator(user)
    provider = oidc.all_providers().get(code)
    if provider is None:
        raise ValidationError(_("This provider does not exist."))
    results = provider_checks.discovery_checks(provider)
    ok = _record_check(user, code, ProviderCheckKind.DISCOVERY, results)
    if ok and provider.source == oidc.DATABASE:
        # Only if the settings tested are still the stored ones.
        IdentityProvider.objects.filter(
            code=code,
            issuer=provider.issuer,
            client_id=provider.client_id,
            token_auth_method=provider.token_auth_method,
            scopes=provider.scopes,
        ).update(validated_at=timezone.now())
    oidc.forget(code)
    return ok, results


def record_sign_in_test(
    user: User, provider: oidc.Provider, claims: dict[str, Any] | None, error: str = ""
) -> bool:
    """The outcome of an operator's test sign-in. Nothing about the identity used is kept: only
    whether the token was valid and whether the domain rule would let it in."""
    results: list[dict[str, str]]
    if claims is None:
        results = [{"check": "sign_in", "outcome": "fail", "detail": error}]
    else:
        results = [{"check": "sign_in", "outcome": "ok", "detail": ""}]
        try:
            oidc._check_domain(provider, claims)
            domain = "ok"
        except oidc.OIDCError:
            domain = "warn"
        results.append({"check": "email_domain", "outcome": domain, "detail": ""})
    ok = _record_check(user, provider.code, ProviderCheckKind.SIGN_IN, results)
    if ok and provider.source == oidc.DATABASE:
        IdentityProvider.objects.filter(code=provider.code).update(sign_in_tested_at=timezone.now())
    return ok
