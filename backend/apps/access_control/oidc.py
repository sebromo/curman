"""OpenID Connect sign-in (ADR 0003): authorization-code flow with PKCE (S256).

The flow state (state, nonce, PKCE verifier, purpose) lives in the server-side session and is
used once. ID tokens are validated with `joserfc` against the provider's published keys: signature,
issuer, audience (and authorized party), expiry, issued-at and nonce. An account is found only by
its bound `(issuer, subject)`; e-mail never establishes a binding, and sign-in never creates
people or accounts. Nothing here records codes, tokens or secrets.
"""

import base64
import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpRequest
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet

from apps.audit import services as audit
from apps.identity.models import ExternalIdentity, ExternalIdentityStatus, User

from . import accounts, secret_store
from .models import IdentityProvider
from .services import require_institution_scope

logger = logging.getLogger(__name__)

SESSION_KEY = "curman_oidc_flow"
# Asymmetric algorithms only: a shared-secret (HS*) ID token would be signed with the client
# secret, and "none" is never acceptable.
_ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512")


class OIDCError(Exception):
    """A sign-in that cannot complete. `code` is a short, non-revealing reason shown to the user
    (unavailable, expired, denied, not_registered, already_linked, failed)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


ENVIRONMENT, DATABASE = "environment", "database"


@dataclass(frozen=True)
class Provider:
    code: str
    name: str
    issuer: str
    discovery_url: str
    client_id: str
    client_secret: str = field(repr=False)
    token_auth_method: str
    scopes: str
    audience: str
    allowed_domains: tuple[str, ...]
    allow_superuser: bool
    enabled: bool = True
    # environment (CURMAN_OIDC_*, read-only) or database (Administration > Authentication).
    source: str = ENVIRONMENT

    @property
    def redirect_uri(self) -> str:
        return redirect_uri(self.code)


def redirect_uri(code: str) -> str:
    return f"{settings.PUBLIC_ORIGIN}/api/v1/auth/oidc/{code}/callback/"


def _from_environment() -> dict[str, Provider]:
    found: dict[str, Provider] = {}
    for code, raw in settings.OIDC_PROVIDERS.items():
        found[code] = Provider(
            code=code,
            name=str(raw["name"]),
            issuer=str(raw["issuer"]),
            discovery_url=str(raw["discovery_url"]),
            client_id=str(raw["client_id"]),
            client_secret=str(raw["client_secret"]),
            token_auth_method=str(raw["token_auth_method"]),
            scopes=str(raw["scopes"]),
            audience=str(raw["audience"]),
            allowed_domains=tuple(raw["allowed_domains"]),  # type: ignore[arg-type]
            allow_superuser=bool(raw["allow_superuser"]),
            enabled=bool(raw.get("enabled")),
            source=ENVIRONMENT,
        )
    return found


def from_record(record: IdentityProvider) -> Provider:
    """The runtime view of a stored provider. The secret is decrypted here, for the token
    request only; a secret that no configured key opens leaves the provider without one."""
    secret = ""
    if record.client_secret_encrypted:
        try:
            secret = secret_store.decrypt(record.client_secret_encrypted)
        except secret_store.SecretsKeyError:
            logger.error("OIDC provider %s: its client secret cannot be decrypted", record.code)
    return Provider(
        code=record.code,
        name=record.name,
        issuer=record.issuer,
        discovery_url=record.effective_discovery_url,
        client_id=record.client_id,
        client_secret=secret,
        token_auth_method=record.token_auth_method,
        scopes=record.scopes,
        audience=record.audience or record.client_id,
        allowed_domains=tuple(str(d) for d in record.allowed_domains),
        allow_superuser=record.allow_superuser,
        enabled=record.enabled,
        source=DATABASE,
    )


def all_providers() -> dict[str, Provider]:
    """Every configured provider, enabled or not. Environment providers come first and keep
    their code: a stored provider can never take it over (the service refuses such codes)."""
    found = _from_environment()
    for record in IdentityProvider.objects.all():
        found.setdefault(record.code, from_record(record))
    return found


def _usable(provider: Provider) -> bool:
    return bool(
        provider.issuer
        and provider.client_id
        and (provider.client_secret or provider.source == ENVIRONMENT)
    )


def providers() -> dict[str, Provider]:
    """Enabled, completely configured providers."""
    return {c: p for c, p in all_providers().items() if p.enabled and _usable(p)}


def get_provider(code: str, *, include_disabled: bool = False) -> Provider:
    """An enabled provider; with `include_disabled`, any usable one (operator tests)."""
    provider = all_providers().get(code)
    if provider is None or not _usable(provider):
        raise OIDCError("unavailable")
    if not provider.enabled and not include_disabled:
        raise OIDCError("unavailable")
    return provider


def forget(code: str) -> None:
    """Drops the cached discovery document and keys of a provider whose settings changed."""
    cache.delete_many([f"oidc-metadata:{code}", f"oidc-jwks:{code}"])


# --- Provider metadata and keys ----------------------------------------------------------------


class FetchError(Exception):
    """A provider document could not be fetched. `reason` is safe to show to the operator."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def is_secure_url(url: str) -> bool:
    """HTTPS, or plain HTTP to this machine (development providers only)."""
    return url.startswith(("https://", "http://localhost", "http://127.0.0.1"))


def fetch_json(url: str) -> dict[str, Any]:
    """GETs a JSON object from a provider: HTTPS only, no redirects followed, a timeout and a
    size cap, so a provider address cannot be turned against other hosts or exhaust memory."""
    if not is_secure_url(url):
        raise FetchError("not_https")
    limit = settings.OIDC_MAX_RESPONSE_BYTES
    try:
        response = requests.get(
            url,
            timeout=settings.OIDC_HTTP_TIMEOUT,
            allow_redirects=False,
            stream=True,
            headers={"Accept": "application/json"},
        )
        try:
            if 300 <= response.status_code < 400:
                raise FetchError("redirect")
            if response.status_code != 200:
                raise FetchError(f"http_{response.status_code}")
            body = b""
            for chunk in response.iter_content(chunk_size=16384):
                body += chunk
                if len(body) > limit:
                    raise FetchError("too_large")
        finally:
            response.close()
        data = json.loads(body)
    except requests.RequestException:
        raise FetchError("unreachable") from None
    except ValueError:
        raise FetchError("not_json") from None
    if not isinstance(data, dict):
        raise FetchError("not_json")
    return data


def _get_json(url: str) -> dict[str, Any]:
    try:
        return fetch_json(url)
    except FetchError:
        raise OIDCError("unavailable") from None


def metadata(provider: Provider) -> dict[str, Any]:
    """The provider's discovery document (cached for an hour). Its issuer must be exactly the
    configured one, so a document cannot redirect trust to another issuer."""
    key = f"oidc-metadata:{provider.code}"
    data: dict[str, Any] | None = cache.get(key)
    if not isinstance(data, dict):
        data = _get_json(provider.discovery_url)
        if data.get("issuer") != provider.issuer:
            raise OIDCError("unavailable")
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not is_secure_url(str(data.get(name, ""))):
                raise OIDCError("unavailable")
        cache.set(key, data, 3600)
    return data


def _keys(provider: Provider, *, refresh: bool = False) -> KeySet:
    key = f"oidc-jwks:{provider.code}"
    data = None if refresh else cache.get(key)
    if not isinstance(data, dict):
        data = _get_json(str(metadata(provider)["jwks_uri"]))
        cache.set(key, data, 3600)
    try:
        return KeySet.import_key_set(data)  # type: ignore[arg-type]
    except JoseError, ValueError, TypeError, KeyError:
        raise OIDCError("unavailable") from None


def validate_id_token(provider: Provider, id_token: str, nonce: str) -> dict[str, Any]:
    """Verifies the ID token's signature and claims; returns the claims. The provider's keys are
    fetched again once if the signature does not verify (key rotation)."""
    offered = metadata(provider).get("id_token_signing_alg_values_supported") or ["RS256"]
    algorithms = [a for a in offered if a in _ALGORITHMS] or ["RS256"]
    token = None
    for refresh in (False, True):
        try:
            token = jwt.decode(id_token, _keys(provider, refresh=refresh), algorithms=algorithms)
            break
        except JoseError:
            continue
        except ValueError, TypeError:
            break
    if token is None:
        raise OIDCError("failed")
    claims: dict[str, Any] = dict(token.claims)
    registry = jwt.JWTClaimsRegistry(
        leeway=60,
        iss={"essential": True, "value": provider.issuer},
        aud={"essential": True, "value": provider.audience},
        sub={"essential": True},
        exp={"essential": True},
        iat={"essential": True},
        nonce={"essential": True, "value": nonce},
    )
    try:
        registry.validate(claims)
    except JoseError:
        raise OIDCError("failed") from None
    audiences = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
    if len(audiences) > 1 and claims.get("azp") != provider.client_id:
        raise OIDCError("failed")
    if "azp" in claims and claims["azp"] != provider.client_id:
        raise OIDCError("failed")
    if not claims.get("sub") or len(str(claims["sub"])) > 255:
        raise OIDCError("failed")
    return claims


# --- Flow --------------------------------------------------------------------------------------


def safe_next(value: str | None) -> str:
    """A local path to return to after sign-in; anything else becomes "/" (no open redirect)."""
    if (
        value
        and value.startswith("/")
        and not value.startswith(("//", "/\\"))
        and url_has_allowed_host_and_scheme(value, allowed_hosts=None)
    ):
        return value
    return "/"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def begin(
    request: HttpRequest,
    provider: Provider,
    *,
    intent: str,
    next_path: str = "/",
    user_id: int | None = None,
    activation_hash: str | None = None,
) -> str:
    """Starts a flow and returns the provider's authorization URL. `intent`: login, link (bind
    to the signed-in `user_id`), activate (bind to the account of a pending activation) or test
    (an operator's test sign-in: tokens are validated, nobody is signed in or bound)."""
    endpoint = str(metadata(provider)["authorization_endpoint"])
    state, nonce, verifier = (
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(32),
        secrets.token_urlsafe(64),
    )
    request.session[SESSION_KEY] = {
        "provider": provider.code,
        "state": state,
        "nonce": nonce,
        "verifier": verifier,
        "intent": intent,
        "next": safe_next(next_path),
        "user_id": user_id,
        "activation": activation_hash,
        "started": int(time.time()),
    }
    params = {
        "response_type": "code",
        "client_id": provider.client_id,
        "redirect_uri": provider.redirect_uri,
        "scope": provider.scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        "code_challenge_method": "S256",
    }
    separator = "&" if "?" in endpoint else "?"
    return f"{endpoint}{separator}{urlencode(params)}"


def _exchange(provider: Provider, code: str, verifier: str) -> dict[str, Any]:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": provider.redirect_uri,
        "code_verifier": verifier,
        "client_id": provider.client_id,
    }
    auth = None
    if provider.token_auth_method == "client_secret_post":  # noqa: S105 — a method name
        data["client_secret"] = provider.client_secret
    else:
        auth = (provider.client_id, provider.client_secret)
    try:
        response = requests.post(
            str(metadata(provider)["token_endpoint"]),
            data=data,
            auth=auth,
            timeout=settings.OIDC_HTTP_TIMEOUT,
            headers={"Accept": "application/json"},
        )
        body = response.json()
    except requests.RequestException, ValueError:
        raise OIDCError("unavailable") from None
    if response.status_code != 200 or not isinstance(body, dict):
        raise OIDCError("failed")
    return body


@dataclass(frozen=True)
class Completed:
    intent: str
    next_path: str
    claims: dict[str, Any]
    user_id: int | None
    activation_hash: str | None


def complete(request: HttpRequest, provider: Provider, params: dict[str, str]) -> Completed:
    """Validates the provider's response against the session's flow (used once) and returns the
    verified claims."""
    flow = request.session.pop(SESSION_KEY, None)
    if (
        not isinstance(flow, dict)
        or flow.get("provider") != provider.code
        or int(time.time()) - int(flow.get("started", 0)) > settings.OIDC_STATE_SECONDS
    ):
        raise OIDCError("expired")
    if not constant_time_compare(str(params.get("state", "")), str(flow["state"])):
        raise OIDCError("expired")
    if params.get("error"):
        raise OIDCError("denied")
    code = params.get("code", "")
    if not code:
        raise OIDCError("failed")
    tokens = _exchange(provider, code, str(flow["verifier"]))
    id_token = tokens.get("id_token")
    if not isinstance(id_token, str):
        raise OIDCError("failed")
    claims = validate_id_token(provider, id_token, str(flow["nonce"]))
    return Completed(
        intent=str(flow["intent"]),
        next_path=str(flow["next"]),
        claims=claims,
        user_id=flow.get("user_id"),
        activation_hash=flow.get("activation"),
    )


# --- Identities ----------------------------------------------------------------------------------


def _fingerprint(issuer: str, subject: str) -> str:
    """Identifies an external identity in security events without recording it."""
    return hashlib.sha256(f"{issuer}|{subject}".encode()).hexdigest()[:16]


def _check_domain(provider: Provider, claims: dict[str, Any]) -> None:
    if not provider.allowed_domains:
        return
    email = str(claims.get("email") or "").lower()
    if (
        claims.get("email_verified") is not True
        or email.rpartition("@")[2] not in provider.allowed_domains
    ):
        raise OIDCError("denied")


def _deny(provider: Provider, claims: dict[str, Any], reason: str) -> OIDCError:
    audit.record(
        actor=None,
        action="oidc.login_denied",
        entity_type="identity.externalidentity",
        entity_label=provider.code,
        changes={
            "reason": reason,
            "identity": _fingerprint(str(claims.get("iss")), str(claims.get("sub"))),
        },
    )
    return OIDCError("not_registered" if reason == "not_registered" else "denied")


def resolve_login(provider: Provider, claims: dict[str, Any]) -> User:
    """The account bound to the verified `(iss, sub)`, if it may sign in."""
    identity = (
        ExternalIdentity.objects.select_related("user")
        .filter(issuer=claims["iss"], subject=claims["sub"], status=ExternalIdentityStatus.ACTIVE)
        .first()
    )
    if identity is None:
        raise _deny(provider, claims, "not_registered")
    try:
        _check_domain(provider, claims)
    except OIDCError:
        raise _deny(provider, claims, "domain") from None
    user = identity.user
    if user.is_superuser and not provider.allow_superuser:
        raise _deny(provider, claims, "superuser")
    if not accounts.can_sign_in(user):
        raise _deny(provider, claims, "account_status")
    ExternalIdentity.objects.filter(pk=identity.pk).update(last_login_at=timezone.now())
    audit.record(
        actor=user,
        action="login",
        entity=user,
        changes={"method": "oidc", "provider": provider.code, "identity": identity.pk},
    )
    return user


def _bind(
    provider: Provider, user: User, issuer: str, subject: str, actor: User | None
) -> ExternalIdentity:
    """Binds `(issuer, subject)` to `user`. A pair already bound to another account is refused,
    whatever its status; the owner may re-bind their own revoked identity."""
    if user.is_superuser and not provider.allow_superuser:
        raise OIDCError("denied")
    existing = (
        ExternalIdentity.objects.select_for_update().filter(issuer=issuer, subject=subject).first()
    )
    if existing is not None:
        if existing.user_id != user.pk:
            raise OIDCError("already_linked")
        if existing.status == ExternalIdentityStatus.ACTIVE:
            return existing
        existing.status, existing.revoked_at, existing.linked_by = (
            ExternalIdentityStatus.ACTIVE,
            None,
            actor,
        )
        existing.save(update_fields=["status", "revoked_at", "linked_by"])
        identity = existing
    else:
        try:
            with transaction.atomic():
                identity = ExternalIdentity.objects.create(
                    user=user,
                    provider=provider.code,
                    issuer=issuer,
                    subject=subject,
                    linked_by=actor,
                )
        except IntegrityError:
            raise OIDCError("already_linked") from None
    audit.record(
        actor=actor,
        action="identity.link",
        entity=user,
        changes={"provider": provider.code, "identity": identity.pk},
    )
    return identity


@transaction.atomic
def link_signed_in(provider: Provider, user: User, claims: dict[str, Any]) -> ExternalIdentity:
    """The owner of a signed-in account binds the identity they just authenticated with."""
    _check_domain(provider, claims)
    if not accounts.can_sign_in(user):
        raise OIDCError("denied")
    return _bind(provider, user, str(claims["iss"]), str(claims["sub"]), user)


def activate(provider: Provider, activation_hash: str, claims: dict[str, Any]) -> User:
    """Completes a pending account's activation with an identity provider: the activation link
    proves the e-mail, the provider proves the identity, and the pair is bound to the account."""
    _check_domain(provider, claims)

    def bind(user: User) -> None:
        _bind(provider, user, str(claims["iss"]), str(claims["sub"]), None)

    try:
        return accounts.activate_with_identity_hash(activation_hash, bind)
    except ValidationError:
        raise OIDCError("expired") from None


@transaction.atomic
def admin_link(*, user: User, provider_code: str, subject: str, actor: User) -> ExternalIdentity:
    """An administrator registers the provider's subject identifier for an account (taken from
    the institution's directory, never derived from e-mail)."""
    require_institution_scope(actor, "identity.change_user")
    accounts.guard_target(actor, user)
    provider = providers().get(provider_code)
    if provider is None:
        raise ValidationError({"provider": _("This identity provider is not configured.")})
    subject = subject.strip()
    if not subject or len(subject) > 255:
        raise ValidationError({"subject": _("Give the identifier assigned by the provider.")})
    try:
        return _bind(provider, user, provider.issuer, subject, actor)
    except OIDCError as exc:
        if exc.code == "already_linked":
            raise ValidationError(
                {"subject": _("This identity is already bound to another account.")}
            ) from None
        raise PermissionDenied from None


@transaction.atomic
def revoke(*, identity_id: int, actor: User) -> ExternalIdentity:
    require_institution_scope(actor, "identity.change_user")
    identity = (
        ExternalIdentity.objects.select_for_update().select_related("user").get(pk=identity_id)
    )
    accounts.guard_target(actor, identity.user)
    if identity.status == ExternalIdentityStatus.REVOKED:
        raise ValidationError(_("This identity is already revoked."))
    identity.status, identity.revoked_at = ExternalIdentityStatus.REVOKED, timezone.now()
    identity.save(update_fields=["status", "revoked_at"])
    audit.record(
        actor=actor,
        action="identity.revoke",
        entity=identity.user,
        changes={"provider": identity.provider, "identity": identity.pk},
    )
    return identity
