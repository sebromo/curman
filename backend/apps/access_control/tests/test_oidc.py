"""OpenID Connect sign-in against a simulated provider with real signed tokens (ADR 0003)."""

import base64
import hashlib
import json
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.cache import cache
from django.test import override_settings
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.identity.models import AccountStatus, ExternalIdentity, User
from apps.organization.models import Person

pytestmark = pytest.mark.django_db

ISSUER = "https://idp.example.edu"
CLIENT_ID = "curman-client"
SECRET = "client-secret-value"
PROVIDERS = {
    "inst": {
        "name": "Universidad",
        "enabled": True,
        "issuer": ISSUER,
        "discovery_url": f"{ISSUER}/.well-known/openid-configuration",
        "client_id": CLIENT_ID,
        "client_secret": SECRET,
        "token_auth_method": "client_secret_basic",
        "scopes": "openid email profile",
        "audience": CLIENT_ID,
        "allowed_domains": [],
        "allow_superuser": False,
    }
}
KEY = RSAKey.generate_key(2048, parameters={"kid": "k1"})
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "k1"})


class FakeResponse:
    def __init__(self, body: Any, status: int = 200) -> None:
        self._body, self.status_code = body, status

    def json(self) -> Any:
        return self._body

    def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]:
        yield json.dumps(self._body).encode()

    def close(self) -> None:
        pass

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(str(self.status_code))


@dataclass
class Provider:
    """The simulated identity provider: discovery, keys and token endpoint."""

    subject: str = "sub-123"
    claims: dict[str, Any] = field(default_factory=dict)
    key: Any = field(default_factory=lambda: KEY)
    token_requests: list[dict[str, Any]] = field(default_factory=list)
    nonce: str = ""
    challenge: str = ""

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        if url.endswith("/.well-known/openid-configuration"):
            return FakeResponse(
                {
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/authorize",
                    "token_endpoint": f"{ISSUER}/token",
                    "jwks_uri": f"{ISSUER}/jwks",
                    "id_token_signing_alg_values_supported": ["RS256", "HS256"],
                    "response_types_supported": ["code"],
                }
            )
        if url == f"{ISSUER}/jwks":
            return FakeResponse(KeySet([KEY]).as_dict(private=False))
        return FakeResponse({}, 404)

    def post(self, url: str, data: dict[str, Any], **kwargs: Any) -> FakeResponse:
        self.token_requests.append({"data": data, "auth": kwargs.get("auth")})
        verifier = data.get("code_verifier", "")
        digest = hashlib.sha256(verifier.encode()).digest()
        expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if expected != self.challenge or data.get("code") != "the-code":
            return FakeResponse({"error": "invalid_grant"}, 400)
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": self.subject,
            "iat": now,
            "exp": now + 300,
            "nonce": self.nonce,
            "email": "ana@example.org",
            "email_verified": True,
            **self.claims,
        }
        claims = {k: v for k, v in claims.items() if v is not None}
        token = jwt.encode({"alg": "RS256", "kid": "k1"}, claims, self.key)
        return FakeResponse({"id_token": token, "access_token": "at", "token_type": "Bearer"})


@pytest.fixture
def idp(monkeypatch: pytest.MonkeyPatch) -> Iterator[Provider]:
    cache.clear()
    provider = Provider()
    monkeypatch.setattr("apps.access_control.oidc.requests.get", provider.get)
    monkeypatch.setattr("apps.access_control.oidc.requests.post", provider.post)
    with override_settings(OIDC_PROVIDERS=PROVIDERS, PUBLIC_ORIGIN="https://curman.example"):
        yield provider
    cache.clear()


def start(browser: APIClient, idp: Provider, path: str = "login/", **query: str) -> dict[str, str]:
    r = browser.get(f"/api/v1/auth/oidc/inst/{path}", query)
    assert r.status_code == 302, r
    return authorize_params(idp, r["Location"])


def authorize_params(idp: Provider, location: str) -> dict[str, str]:
    assert location.startswith(f"{ISSUER}/authorize?")
    params = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    return params


def callback(browser: APIClient, state: str, code: str = "the-code") -> str:
    r = browser.get("/api/v1/auth/oidc/inst/callback/", {"code": code, "state": state})
    assert r.status_code == 302
    return str(r["Location"])


def signed_in(browser: APIClient) -> bool:
    return bool(browser.get("/api/v1/auth/session/").json()["authenticated"])


@pytest.fixture
def ana(make_user: Callable[..., User]) -> User:
    user = make_user("ana@example.org", email="ana@example.org")
    return user


def bind(user: User, subject: str = "sub-123") -> ExternalIdentity:
    return ExternalIdentity.objects.create(
        user=user, provider="inst", issuer=ISSUER, subject=subject
    )


# --- Discovery -----------------------------------------------------------------------------------


def test_providers_are_public_without_secrets(idp: Provider) -> None:
    body = APIClient().get("/api/v1/auth/oidc/providers/").json()
    assert body == [{"code": "inst", "name": "Universidad", "domains": []}]
    assert SECRET not in str(body) and CLIENT_ID not in str(body)


def test_unconfigured_provider_is_unavailable(idp: Provider) -> None:
    r = APIClient().get("/api/v1/auth/oidc/other/login/")
    assert r.status_code == 302 and "oidc_error=unavailable" in r["Location"]


# --- Sign-in --------------------------------------------------------------------------------


def test_sign_in_with_pkce_state_and_nonce(idp: Provider, ana: User) -> None:
    identity = bind(ana)
    browser = APIClient()
    params = start(browser, idp, next="/quality")
    assert params["code_challenge_method"] == "S256" and params["response_type"] == "code"
    assert params["redirect_uri"] == "https://curman.example/api/v1/auth/oidc/inst/callback/"
    before = browser.session.session_key
    assert callback(browser, params["state"]) == "https://curman.example/quality"
    assert signed_in(browser) and browser.session.session_key != before
    # The secret went to the token endpoint only, with the PKCE verifier.
    request = idp.token_requests[-1]
    assert request["auth"] == (CLIENT_ID, SECRET) and request["data"]["code_verifier"]
    identity.refresh_from_db()
    assert identity.last_login_at is not None
    record = AuditRecord.objects.filter(action="login").latest("id")
    assert record.changes["method"] == "oidc"
    everything = str(list(AuditRecord.objects.values_list("changes", "context", "entity_label")))
    assert "the-code" not in everything and SECRET not in everything


def test_state_is_single_use_and_bound_to_the_session(idp: Provider, ana: User) -> None:
    bind(ana)
    browser = APIClient()
    params = start(browser, idp)
    assert "oidc_error=expired" in callback(APIClient(), params["state"])  # other browser
    assert "oidc_error=expired" in callback(browser, "forged-state")
    assert "oidc_error=expired" in callback(browser, params["state"])  # already consumed
    assert not signed_in(browser)


def test_pkce_is_enforced(idp: Provider, ana: User) -> None:
    bind(ana)
    browser = APIClient()
    params = start(browser, idp)
    idp.challenge = "something-else"
    assert "oidc_error=failed" in callback(browser, params["state"])
    assert not signed_in(browser)


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://evil.example"},
        {"aud": "another-client"},
        {"aud": [CLIENT_ID, "another"]},  # several audiences need azp = our client
        {"azp": "another-client"},
        {"exp": 1000},
        {"iat": None},
        {"nonce": "replayed-nonce"},
        {"sub": None},
    ],
)
def test_invalid_id_tokens_are_rejected(idp: Provider, ana: User, claims: dict[str, Any]) -> None:
    bind(ana)
    browser = APIClient()
    params = start(browser, idp)
    idp.claims = claims
    assert "oidc_error=failed" in callback(browser, params["state"])
    assert not signed_in(browser)


def test_signature_from_an_untrusted_key_is_rejected(idp: Provider, ana: User) -> None:
    bind(ana)
    browser = APIClient()
    params = start(browser, idp)
    idp.key = OTHER_KEY
    assert "oidc_error=failed" in callback(browser, params["state"])
    assert not signed_in(browser)


def test_unknown_identity_is_denied_even_with_a_matching_email(idp: Provider, ana: User) -> None:
    browser = APIClient()
    params = start(browser, idp)
    location = callback(browser, params["state"])
    assert "oidc_error=not_registered" in location and not signed_in(browser)
    assert not ExternalIdentity.objects.exists()  # e-mail equality never binds
    assert not Person.objects.filter(email="sub-123").exists()
    denied = AuditRecord.objects.get(action="oidc.login_denied")
    assert "sub-123" not in str(denied.changes) and denied.changes["reason"] == "not_registered"


def test_email_change_keeps_the_binding(idp: Provider, ana: User) -> None:
    bind(ana)
    Person.objects.filter(user=ana).update(email="new@example.org")
    User.objects.filter(pk=ana.pk).update(username="new@example.org", email="new@example.org")
    browser = APIClient()
    params = start(browser, idp)
    idp.claims = {"email": "new@example.org"}
    callback(browser, params["state"])
    assert signed_in(browser)
    assert ExternalIdentity.objects.get().user_id == ana.pk


@pytest.mark.parametrize("state", ["pending", "suspended", "deactivated", "inactive_person"])
def test_accounts_that_may_not_sign_in_are_denied(idp: Provider, ana: User, state: str) -> None:
    bind(ana)
    if state == "inactive_person":
        Person.objects.filter(user=ana).update(is_active=False)
    else:
        ana.account_status = AccountStatus(state)
        ana.save()
    browser = APIClient()
    params = start(browser, idp)
    assert "oidc_error=denied" in callback(browser, params["state"])
    assert not signed_in(browser)


def test_revoked_identity_is_denied(idp: Provider, ana: User) -> None:
    identity = bind(ana)
    identity.status = "revoked"
    identity.save()
    browser = APIClient()
    params = start(browser, idp)
    assert "oidc_error=not_registered" in callback(browser, params["state"])


def test_superuser_uses_oidc_only_when_enabled(idp: Provider, admin: User) -> None:
    bind(admin)
    browser = APIClient()
    params = start(browser, idp)
    assert "oidc_error=denied" in callback(browser, params["state"])
    providers = {"inst": {**PROVIDERS["inst"], "allow_superuser": True}}
    with override_settings(OIDC_PROVIDERS=providers):
        params = start(browser, idp)
        callback(browser, params["state"])
    assert signed_in(browser)


def test_allowed_domains_require_a_verified_institutional_email(idp: Provider, ana: User) -> None:
    bind(ana)
    providers = {"inst": {**PROVIDERS["inst"], "allowed_domains": ["example.edu"]}}
    with override_settings(OIDC_PROVIDERS=providers):
        browser = APIClient()
        params = start(browser, idp)
        assert "oidc_error=denied" in callback(browser, params["state"])
        params = start(browser, idp)
        idp.claims = {"email": "ana@example.edu", "email_verified": False}
        assert "oidc_error=denied" in callback(browser, params["state"])
        params = start(browser, idp)
        idp.claims = {"email": "ana@example.edu", "email_verified": True}
        callback(browser, params["state"])
        assert signed_in(browser)


def test_next_path_cannot_redirect_elsewhere(idp: Provider, ana: User) -> None:
    bind(ana)
    for target in ("https://evil.example/", "//evil.example", "/\\evil.example"):
        browser = APIClient()
        params = start(browser, idp, next=target)
        assert callback(browser, params["state"]) == "https://curman.example/"


def test_provider_error_and_unavailable_provider(idp: Provider, monkeypatch: Any) -> None:
    browser = APIClient()
    params = start(browser, idp)
    r = browser.get(
        "/api/v1/auth/oidc/inst/callback/", {"state": params["state"], "error": "access_denied"}
    )
    assert "oidc_error=denied" in r["Location"]
    cache.clear()
    monkeypatch.setattr(
        "apps.access_control.oidc.requests.get", lambda *a, **k: FakeResponse({}, 500)
    )
    r = APIClient().get("/api/v1/auth/oidc/inst/login/")
    assert "oidc_error=unavailable" in r["Location"]


# --- Binding --------------------------------------------------------------------------------


def test_signed_in_owner_links_their_identity(idp: Provider, ana: User) -> None:
    browser = APIClient()
    browser.force_login(ana, backend="apps.access_control.backends.AccountBackend")
    r = browser.post("/api/v1/auth/oidc/inst/link/")
    assert r.status_code == 200
    params = authorize_params(idp, r.json()["redirect_url"])
    location = callback(browser, params["state"])
    assert location == "https://curman.example/account?oidc_linked=inst"
    identity = ExternalIdentity.objects.get()
    assert (identity.user_id, identity.issuer, identity.subject) == (ana.pk, ISSUER, "sub-123")
    assert AuditRecord.objects.filter(action="identity.link").exists()


def test_identity_bound_elsewhere_cannot_be_taken(
    idp: Provider, ana: User, make_user: Callable[..., User]
) -> None:
    bind(make_user("other"))
    browser = APIClient()
    browser.force_login(ana, backend="apps.access_control.backends.AccountBackend")
    params = authorize_params(
        idp, browser.post("/api/v1/auth/oidc/inst/link/").json()["redirect_url"]
    )
    assert "oidc_error=already_linked" in callback(browser, params["state"])
    assert ExternalIdentity.objects.get().user.username == "other"


def test_link_requires_sign_in(idp: Provider) -> None:
    assert APIClient().post("/api/v1/auth/oidc/inst/link/").status_code == 403


def test_activation_with_the_provider(idp: Provider, admin: User) -> None:
    from django.core import mail

    r = APIClient()
    r.force_authenticate(admin)
    created = r.post(
        "/api/v1/people/",
        {
            "first_name": "Ana",
            "last_name": "Pérez",
            "person_type": "teacher",
            "email": "ana@example.org",
            "create_account": True,
        },
        format="json",
    ).json()
    token = str(mail.outbox[-1].body).split("#token=")[1].split()[0]
    browser = APIClient()
    assert (
        browser.post(
            "/api/v1/auth/oidc/inst/activate/", {"token": "bad"}, format="json"
        ).status_code
        == 400
    )
    started = browser.post("/api/v1/auth/oidc/inst/activate/", {"token": token}, format="json")
    assert started.status_code == 200
    params = authorize_params(idp, started.json()["redirect_url"])
    callback(browser, params["state"])
    assert signed_in(browser)
    user = User.objects.get(pk=created["account"]["id"])
    assert user.account_status == AccountStatus.ACTIVE and not user.has_usable_password()
    assert ExternalIdentity.objects.get().user_id == user.pk
    # The link was used.
    again = APIClient().post("/api/v1/auth/oidc/inst/activate/", {"token": token}, format="json")
    assert again.status_code == 400


def test_administrator_registers_and_revokes_a_subject(
    idp: Provider, admin: User, ana: User, make_user: Callable[..., User]
) -> None:
    other = make_user("other")
    c = APIClient()
    c.force_authenticate(admin)
    r = c.post(
        f"/api/v1/users/{ana.pk}/identities/",
        {"provider": "inst", "subject": "sub-123"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    identity = r.json()["identities"][0]
    assert identity["provider"] == "inst" and "subject" not in identity
    browser = APIClient()
    params = start(browser, idp)
    callback(browser, params["state"])
    assert signed_in(browser)
    r = c.post(
        f"/api/v1/users/{ana.pk}/revoke-identity/", {"identity": identity["id"]}, format="json"
    )
    assert r.json()["identities"][0]["status"] == "revoked"
    assert not signed_in(APIClient())
    # The same subject cannot be registered for another account.
    r = c.post(
        f"/api/v1/users/{other.pk}/identities/",
        {"provider": "inst", "subject": "sub-123"},
        format="json",
    )
    assert r.status_code == 400


def test_institutional_admin_cannot_bind_identities_to_a_superuser(
    idp: Provider, admin: User, make_user: Callable[..., User], grant: Any
) -> None:
    manager = make_user("manager")
    grant(manager, ["identity.view_user", "identity.change_user"])
    c = APIClient()
    c.force_authenticate(manager)
    r = c.post(
        f"/api/v1/users/{admin.pk}/identities/", {"provider": "inst", "subject": "x"}, format="json"
    )
    assert r.status_code == 403
