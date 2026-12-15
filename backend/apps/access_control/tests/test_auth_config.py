"""Administration > Authentication (ADR 0005): providers stored in the database, encrypted
write-only secrets, operator-only access with password confirmation, tests and audit."""

import json
from collections.abc import Callable, Iterator
from io import StringIO
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import PASSWORD
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.access_control import oidc, secret_store
from apps.access_control.checks import stored_secrets
from apps.access_control.models import IdentityProvider, ProviderCheck
from apps.audit.models import AuditRecord
from apps.identity.models import ExternalIdentity, User

from .test_oidc import CLIENT_ID, ISSUER, FakeResponse
from .test_oidc import Provider as FakeIdP

pytestmark = pytest.mark.django_db

SECRET = "stored-client-secret-1"
BASE = "/api/v1/auth-config"
FORM = {
    "code": "uni",
    "name": "Universidad",
    "issuer": ISSUER,
    "client_id": CLIENT_ID,
    "client_secret": SECRET,
    "allowed_domains": ["Example.org"],
}


@pytest.fixture
def idp(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeIdP]:
    cache.clear()
    provider = FakeIdP()
    monkeypatch.setattr("apps.access_control.oidc.requests.get", provider.get)
    monkeypatch.setattr("apps.access_control.oidc.requests.post", provider.post)
    with override_settings(
        OIDC_PROVIDERS={},
        PUBLIC_ORIGIN="https://curman.example",
        ALLOWED_HOSTS=["curman.example", "testserver"],
        DEBUG=False,
    ):
        yield provider
    cache.clear()


@pytest.fixture
def operator(admin: User) -> User:
    admin.set_password(PASSWORD)
    admin.save()
    return admin


@pytest.fixture
def browser(operator: User) -> APIClient:
    """A real session (password confirmation lives in it), confirmed."""
    client = APIClient()
    client.force_login(operator)
    r = client.post(f"{BASE}/confirm/", {"password": PASSWORD}, format="json")
    assert r.status_code == 200, r.json()
    return client


def create(browser: APIClient, **changes: Any) -> dict[str, Any]:
    r = browser.post(f"{BASE}/providers/", {**FORM, **changes}, format="json")
    assert r.status_code == 201, r.json()
    body: dict[str, Any] = r.json()
    return body


def enable(browser: APIClient, code: str = "uni") -> None:
    r = browser.post(f"{BASE}/providers/{code}/test/")
    assert r.status_code == 200 and r.json()["ok"], r.json()
    r = browser.post(f"{BASE}/providers/{code}/enable/")
    assert r.status_code == 200, r.json()


# --- Authorization -------------------------------------------------------------------------------


def test_only_superusers_reach_the_settings(
    idp: FakeIdP,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[[User | None], APIClient],
) -> None:
    staff = make_user("staff")
    grant(staff, ["identity.change_user", "identity.view_user", "audit.view_auditrecord"])
    for client in (APIClient(), client_for(staff)):
        assert client.get(f"{BASE}/").status_code == 403
        assert client.get(f"{BASE}/providers/").status_code == 403
        assert client.post(f"{BASE}/providers/", FORM, format="json").status_code == 403
        assert client.post(f"{BASE}/providers/uni/test/").status_code == 403
        assert client.post(f"{BASE}/confirm/", {"password": "x"}, format="json").status_code == 403
    assert not IdentityProvider.objects.exists()


def test_changes_need_a_recent_password_confirmation(
    idp: FakeIdP, operator: User, settings: Any
) -> None:
    client = APIClient()
    client.force_login(operator)
    assert client.get(f"{BASE}/").json()["confirmed_until"] is None
    assert client.post(f"{BASE}/providers/", FORM, format="json").status_code == 403
    wrong = client.post(f"{BASE}/confirm/", {"password": "wrong"}, format="json")
    assert wrong.status_code == 400
    assert AuditRecord.objects.filter(action="auth_config.confirm_failed").exists()
    ok = client.post(f"{BASE}/confirm/", {"password": PASSWORD}, format="json")
    assert ok.status_code == 200 and ok.json()["confirmed_until"]
    assert client.post(f"{BASE}/providers/", FORM, format="json").status_code == 201
    settings.AUTH_CONFIG_CONFIRM_SECONDS = -1
    r = client.patch(f"{BASE}/providers/uni/", {"name": "Other"}, format="json")
    assert r.status_code == 403


# --- Secrets -------------------------------------------------------------------------------------


def test_secret_is_encrypted_and_never_returned(idp: FakeIdP, browser: APIClient) -> None:
    body = create(browser)
    assert body["secret_set"] is True and "client_secret" not in body
    stored = IdentityProvider.objects.get(code="uni")
    assert SECRET not in stored.client_secret_encrypted
    assert secret_store.decrypt(stored.client_secret_encrypted) == SECRET
    everything = json.dumps(browser.get(f"{BASE}/providers/").json())
    everything += json.dumps(browser.get(f"{BASE}/providers/uni/history/").json())
    everything += json.dumps(list(AuditRecord.objects.values("changes")), default=str)
    assert SECRET not in everything and stored.client_secret_encrypted not in everything
    assert body["allowed_domains"] == ["example.org"]
    assert body["redirect_uri"] == "https://curman.example/api/v1/auth/oidc/uni/callback/"


def test_secret_needs_the_secrets_key(idp: FakeIdP, browser: APIClient, settings: Any) -> None:
    settings.SECRETS_KEYS = []
    r = browser.post(f"{BASE}/providers/", FORM, format="json")
    assert r.status_code == 400 and "client_secret" in r.json()


def test_rotating_the_secret_is_audited_and_used(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    enable(browser)
    r = browser.patch(f"{BASE}/providers/uni/", {"client_secret": "new-secret"}, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["enabled"] is True and r.json()["validated_at"]
    record = AuditRecord.objects.filter(action="auth_config.provider_update").latest("id")
    assert record.changes["secret"] == "replaced"
    # An empty secret keeps the stored one.
    browser.patch(f"{BASE}/providers/uni/", {"client_secret": "", "name": "U"}, format="json")
    stored = IdentityProvider.objects.get(code="uni")
    assert secret_store.decrypt(stored.client_secret_encrypted) == "new-secret"
    # The next sign-in authenticates with the new secret.
    client = APIClient()
    location = client.get("/api/v1/auth/oidc/uni/login/")["Location"]
    params = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    client.get("/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": params["state"]})
    assert idp.token_requests[-1]["auth"] == (CLIENT_ID, "new-secret")


def test_key_rotation_reencrypts_every_secret(
    idp: FakeIdP, browser: APIClient, settings: Any
) -> None:
    create(browser)
    old = IdentityProvider.objects.get(code="uni").client_secret_encrypted
    settings.SECRETS_KEYS = ["a-new-secrets-key-0123456789abcdefgh", *settings.SECRETS_KEYS]
    call_command("rotate_secrets_key", stdout=StringIO())
    new = IdentityProvider.objects.get(code="uni").client_secret_encrypted
    assert new != old
    settings.SECRETS_KEYS = settings.SECRETS_KEYS[:1]
    assert secret_store.decrypt(new) == SECRET
    settings.SECRETS_KEYS = ["unrelated-key-0123456789abcdefghijk"]
    with pytest.raises(CommandError):
        call_command("rotate_secrets_key", stdout=StringIO())


def test_startup_check_refuses_stored_secrets_without_a_key(
    idp: FakeIdP, browser: APIClient, settings: Any
) -> None:
    assert stored_secrets(databases=["default"]) == []
    create(browser)
    assert stored_secrets(databases=["default"]) == []
    settings.SECRETS_KEYS = []
    assert [m.id for m in stored_secrets(databases=["default"])] == ["access_control.E001"]
    settings.SECRETS_KEYS = ["unrelated-key-0123456789abcdefghijk"]
    assert [m.id for m in stored_secrets(databases=["default"])] == ["access_control.W001"]


# --- Lifecycle -----------------------------------------------------------------------------------


def test_provider_is_enabled_only_after_a_passing_test(
    idp: FakeIdP, browser: APIClient, make_user: Callable[..., User]
) -> None:
    body = create(browser)
    assert body["enabled"] is False and body["validated_at"] is None
    assert APIClient().get("/api/v1/auth/oidc/providers/").json() == []
    r = browser.post(f"{BASE}/providers/uni/enable/")
    assert r.status_code == 400
    enable(browser)
    assert [p["code"] for p in APIClient().get("/api/v1/auth/oidc/providers/").json()] == ["uni"]
    # A real sign-in through the stored provider, with its decrypted secret.
    ana = make_user("ana@example.org", email="ana@example.org")
    ExternalIdentity.objects.create(user=ana, provider="uni", issuer=ISSUER, subject="sub-123")
    client = APIClient()
    location = client.get("/api/v1/auth/oidc/uni/login/")["Location"]
    params = {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    back = client.get(
        "/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": params["state"]}
    )
    assert back["Location"] == "https://curman.example/"
    assert idp.token_requests[-1]["auth"] == (CLIENT_ID, SECRET)
    assert client.get("/api/v1/auth/session/").json()["authenticated"] is True
    actions = set(AuditRecord.objects.values_list("action", flat=True))
    assert {"auth_config.provider_create", "auth_config.provider_enable"} <= actions


def test_changing_tested_settings_clears_the_validation(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    browser.post(f"{BASE}/providers/uni/test/")
    assert IdentityProvider.objects.get(code="uni").validated_at is not None
    browser.patch(f"{BASE}/providers/uni/", {"name": "Renamed"}, format="json")
    assert IdentityProvider.objects.get(code="uni").validated_at is not None
    browser.patch(f"{BASE}/providers/uni/", {"client_id": "other"}, format="json")
    assert IdentityProvider.objects.get(code="uni").validated_at is None
    assert browser.post(f"{BASE}/providers/uni/enable/").status_code == 400


def test_failing_edit_of_an_enabled_provider_is_refused(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    enable(browser)
    r = browser.patch(
        f"{BASE}/providers/uni/", {"issuer": "https://other.example.edu"}, format="json"
    )
    assert r.status_code == 400 and "checks" in r.json()
    stored = IdentityProvider.objects.get(code="uni")
    assert stored.issuer == ISSUER and stored.enabled and stored.validated_at


def test_disable_and_delete(
    idp: FakeIdP, browser: APIClient, make_user: Callable[..., User]
) -> None:
    create(browser)
    enable(browser)
    assert browser.delete(f"{BASE}/providers/uni/").status_code == 400  # enabled
    ana = make_user("ana")
    ExternalIdentity.objects.create(user=ana, provider="uni", issuer=ISSUER, subject="s")
    assert browser.get(f"{BASE}/providers/uni/").json()["linked_identities"] == 1
    assert browser.post(f"{BASE}/providers/uni/disable/").json()["enabled"] is False
    assert APIClient().get("/api/v1/auth/oidc/providers/").json() == []
    assert browser.delete(f"{BASE}/providers/uni/").status_code == 400  # identities bound
    create(browser, code="spare")
    assert browser.delete(f"{BASE}/providers/spare/").status_code == 204
    assert AuditRecord.objects.filter(action="auth_config.provider_delete").exists()


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"code": "Bad Code"}, "code"),
        ({"issuer": "http://idp.example.edu"}, "issuer"),
        ({"discovery_url": "ftp://x"}, "discovery_url"),
        ({"scopes": "email profile"}, "scopes"),
        ({"allowed_domains": ["not a domain"]}, "allowed_domains"),
        ({"client_id": ""}, "client_id"),
    ],
)
def test_invalid_settings_are_refused(
    idp: FakeIdP, browser: APIClient, changes: dict[str, Any], field: str
) -> None:
    r = browser.post(f"{BASE}/providers/", {**FORM, **changes}, format="json")
    assert r.status_code == 400 and field in r.json(), r.json()


def test_environment_providers_are_listed_read_only(
    idp: FakeIdP, browser: APIClient, settings: Any
) -> None:
    from .test_oidc import PROVIDERS

    settings.OIDC_PROVIDERS = PROVIDERS
    listed = browser.get(f"{BASE}/providers/").json()
    assert [(p["code"], p["configured_in"]) for p in listed] == [("inst", "environment")]
    assert listed[0]["secret_set"] is True and "client_secret" not in listed[0]
    r = browser.post(f"{BASE}/providers/", {**FORM, "code": "inst"}, format="json")
    assert r.status_code == 400
    assert browser.patch(f"{BASE}/providers/inst/", {"name": "x"}, format="json").status_code == 400
    assert browser.post(f"{BASE}/providers/inst/disable/").status_code == 400
    assert browser.post(f"{BASE}/providers/inst/test/").json()["ok"] is True


# --- Tests of the provider -----------------------------------------------------------------------


def test_discovery_test_reports_each_check(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    outcomes = {r["check"]: r["outcome"] for r in body["results"]}
    assert outcomes["discovery_reachable"] == "ok"
    assert outcomes["issuer_matches"] == "ok"
    assert outcomes["keys_available"] == "ok"
    assert outcomes["callback_uri"] == "ok"
    checks = browser.get(f"{BASE}/providers/uni/checks/").json()
    assert checks[0]["kind"] == "discovery" and checks[0]["ok"] is True


def test_discovery_test_fails_on_a_foreign_issuer(
    idp: FakeIdP, browser: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    create(browser)
    original = idp.get

    def lying(url: str, **kwargs: Any) -> FakeResponse:
        response = original(url, **kwargs)
        if url.endswith("openid-configuration"):
            return FakeResponse({**response.json(), "issuer": "https://evil.example"})
        return response

    monkeypatch.setattr("apps.access_control.oidc.requests.get", lying)
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    assert body["ok"] is False
    assert {r["check"]: r["outcome"] for r in body["results"]}["issuer_matches"] == "fail"
    assert IdentityProvider.objects.get(code="uni").validated_at is None


def test_provider_fetches_refuse_redirects_and_oversized_documents(
    idp: FakeIdP, browser: APIClient, monkeypatch: pytest.MonkeyPatch, settings: Any
) -> None:
    create(browser)
    seen: dict[str, Any] = {}

    def redirecting(url: str, **kwargs: Any) -> FakeResponse:
        seen.update(kwargs)
        return FakeResponse({}, 302)

    monkeypatch.setattr("apps.access_control.oidc.requests.get", redirecting)
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    reachable = next(r for r in body["results"] if r["check"] == "discovery_reachable")
    assert reachable == {"check": "discovery_reachable", "outcome": "fail", "detail": "redirect"}
    assert seen["allow_redirects"] is False and seen["timeout"]
    monkeypatch.setattr("apps.access_control.oidc.requests.get", idp.get)
    settings.OIDC_MAX_RESPONSE_BYTES = 10
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    reachable = next(r for r in body["results"] if r["check"] == "discovery_reachable")
    assert reachable["detail"] == "too_large"


def test_callback_check_needs_an_allowed_https_origin(
    idp: FakeIdP, browser: APIClient, settings: Any
) -> None:
    create(browser)
    settings.PUBLIC_ORIGIN = "http://curman.example"
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    assert {r["check"]: r["outcome"] for r in body["results"]}["callback_uri"] == "fail"
    settings.PUBLIC_ORIGIN = "https://elsewhere.example"
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    assert {r["check"]: r["outcome"] for r in body["results"]}["callback_uri"] == "fail"


def test_test_sign_in_validates_without_signing_in_or_binding(
    idp: FakeIdP, browser: APIClient, operator: User
) -> None:
    create(browser)  # disabled: the test works before enabling
    r = browser.post(f"{BASE}/providers/uni/test-sign-in/")
    assert r.status_code == 200, r.json()
    params = {k: v[0] for k, v in parse_qs(urlparse(r.json()["redirect_url"]).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    back = browser.get(
        "/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": params["state"]}
    )
    assert back["Location"] == (
        "https://curman.example/administration/authentication?test_provider=uni&test_result=ok"
    )
    assert not ExternalIdentity.objects.exists()
    session = browser.get("/api/v1/auth/session/").json()
    assert session["user"]["id"] == operator.pk
    check = ProviderCheck.objects.get(kind="sign_in")
    assert check.ok and "sub-123" not in json.dumps(check.results)
    assert IdentityProvider.objects.get(code="uni").sign_in_tested_at is not None


def test_failed_test_sign_in_is_recorded(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    r = browser.post(f"{BASE}/providers/uni/test-sign-in/")
    params = {k: v[0] for k, v in parse_qs(urlparse(r.json()["redirect_url"]).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    back = browser.get("/api/v1/auth/oidc/uni/callback/", {"code": "bad", "state": params["state"]})
    assert back["Location"].endswith("test_provider=uni&test_result=failed")
    assert ProviderCheck.objects.get(kind="sign_in").ok is False


def test_history_lists_the_changes(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    browser.patch(f"{BASE}/providers/uni/", {"name": "Renamed"}, format="json")
    browser.post(f"{BASE}/providers/uni/test/")
    actions = [r["action"] for r in browser.get(f"{BASE}/providers/uni/history/").json()]
    assert actions == [
        "auth_config.provider_test_discovery",
        "auth_config.provider_update",
        "auth_config.provider_create",
    ]


# --- Edge cases ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": ""}, "name"),
        ({"client_id": " "}, "client_id"),
        ({"code": ""}, "code"),
        ({"audience": "a" * 300}, "audience"),
        ({"issuer": ""}, "issuer"),
    ],
)
def test_more_invalid_settings(
    idp: FakeIdP, browser: APIClient, changes: dict[str, Any], field: str
) -> None:
    r = browser.post(f"{BASE}/providers/", {**FORM, **changes}, format="json")
    assert r.status_code == 400 and field in r.json(), r.json()


def test_unknown_providers_and_idempotent_toggles(idp: FakeIdP, browser: APIClient) -> None:
    assert browser.patch(f"{BASE}/providers/nope/", {"name": "x"}, format="json").status_code == 400
    assert browser.post(f"{BASE}/providers/nope/test/").status_code == 400
    assert browser.get(f"{BASE}/providers/nope/").status_code == 400
    create(browser)
    r = browser.patch(
        f"{BASE}/providers/uni/",
        {
            "allow_superuser": True,
            "audience": "aud",
            "scopes": "openid  email openid",
            "token_auth_method": "client_secret_post",
            "discovery_url": "",
        },
        format="json",
    )
    assert r.json()["scopes"] == "openid email"
    assert r.json()["token_auth_method"] == "client_secret_post"
    assert browser.patch(f"{BASE}/providers/uni/", {}, format="json").status_code == 200
    assert r.json()["allow_superuser"] is True and r.json()["audience"] == "aud"
    assert browser.post(f"{BASE}/providers/uni/disable/").json()["enabled"] is False


def test_provider_without_secret_fails_its_test(idp: FakeIdP, browser: APIClient) -> None:
    create(browser, client_secret="")
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    assert body["ok"] is False
    assert {r["check"]: r["outcome"] for r in body["results"]}["client_secret"] == "fail"
    assert browser.post(f"{BASE}/providers/uni/enable/").status_code == 400


def test_secret_no_key_opens_leaves_the_provider_unusable(
    idp: FakeIdP, browser: APIClient, settings: Any
) -> None:
    create(browser)
    enable(browser)
    settings.SECRETS_KEYS = ["unrelated-key-0123456789abcdefghijk"]
    assert APIClient().get("/api/v1/auth/oidc/providers/").json() == []
    settings.SECRETS_KEYS = []
    with pytest.raises(secret_store.SecretsKeyError):
        secret_store.decrypt("anything")
    assert stored_secrets(databases=None) == []
    with pytest.raises(CommandError):
        call_command("rotate_secrets_key", stdout=StringIO())


@pytest.mark.parametrize(
    ("document", "check", "outcome"),
    [
        ({"response_types_supported": ["id_token"]}, "code_flow", "fail"),
        ({"code_challenge_methods_supported": ["plain"]}, "pkce_s256", "fail"),
        ({"code_challenge_methods_supported": ["S256"]}, "pkce_s256", "ok"),
        (
            {"token_endpoint_auth_methods_supported": ["private_key_jwt"]},
            "token_auth_method",
            "fail",
        ),
        ({"id_token_signing_alg_values_supported": ["HS256"]}, "signing_algorithms", "fail"),
        ({"scopes_supported": ["openid"]}, "scopes_supported", "warn"),
        ({"scopes_supported": ["openid", "email", "profile"]}, "scopes_supported", "ok"),
        ({"jwks_uri": "http://idp.example.edu/jwks"}, "endpoints_https", "fail"),
        ({"jwks_uri": f"{ISSUER}/missing"}, "keys_available", "fail"),
        ({"jwks_uri": f"{ISSUER}/bad-keys"}, "keys_available", "fail"),
    ],
)
def test_discovery_checks_judge_the_published_metadata(
    idp: FakeIdP,
    browser: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    document: dict[str, Any],
    check: str,
    outcome: str,
) -> None:
    create(browser)
    original = idp.get

    def publishing(url: str, **kwargs: Any) -> FakeResponse:
        if url.endswith("openid-configuration"):
            return FakeResponse({**original(url, **kwargs).json(), **document})
        if url.endswith("/bad-keys"):
            return FakeResponse({"keys": [{"kty": "nonsense"}]})
        return original(url, **kwargs)

    monkeypatch.setattr("apps.access_control.oidc.requests.get", publishing)
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    assert {r["check"]: r["outcome"] for r in body["results"]}[check] == outcome


@pytest.mark.parametrize(
    ("behaviour", "reason"),
    [("raise", "unreachable"), ("text", "not_json"), ("list", "not_json"), ("500", "http_500")],
)
def test_fetch_failures_are_named(
    idp: FakeIdP,
    browser: APIClient,
    monkeypatch: pytest.MonkeyPatch,
    behaviour: str,
    reason: str,
) -> None:
    import requests

    create(browser)

    class Raw(FakeResponse):
        def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]:
            yield b"<html>"

    def failing(url: str, **kwargs: Any) -> FakeResponse:
        if behaviour == "raise":
            raise requests.ConnectionError("down")
        if behaviour == "text":
            return Raw({})
        if behaviour == "list":
            return FakeResponse([1, 2])
        return FakeResponse({}, 500)

    monkeypatch.setattr("apps.access_control.oidc.requests.get", failing)
    body = browser.post(f"{BASE}/providers/uni/test/").json()
    found = next(r for r in body["results"] if r["check"] == "discovery_reachable")
    assert found["detail"] == reason


def test_plain_http_provider_documents_are_not_fetched(idp: FakeIdP) -> None:
    from apps.access_control import oidc

    with pytest.raises(oidc.FetchError) as caught:
        oidc.fetch_json("http://idp.example.edu/.well-known/openid-configuration")
    assert caught.value.reason == "not_https"


def test_test_sign_in_belongs_to_an_operator(
    idp: FakeIdP, browser: APIClient, operator: User
) -> None:
    create(browser)
    r = browser.post(f"{BASE}/providers/uni/test-sign-in/")
    params = {k: v[0] for k, v in parse_qs(urlparse(r.json()["redirect_url"]).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    # The flow names another operator than the one now signed in: refused, not recorded.
    session = browser.session
    flow = session[oidc.SESSION_KEY]
    session[oidc.SESSION_KEY] = {**flow, "user_id": operator.pk + 1000}
    session.save()
    back = browser.get(
        "/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": params["state"]}
    )
    assert back["Location"].endswith("test_result=expired")
    assert not ProviderCheck.objects.filter(kind="sign_in").exists()


def test_test_sign_in_of_a_removed_provider(idp: FakeIdP, browser: APIClient) -> None:
    create(browser)
    r = browser.post(f"{BASE}/providers/uni/test-sign-in/")
    state = parse_qs(urlparse(r.json()["redirect_url"]).query)["state"][0]
    browser.delete(f"{BASE}/providers/uni/")
    back = browser.get("/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": state})
    assert back["Location"].endswith("test_provider=uni&test_result=unavailable")
    assert browser.post(f"{BASE}/providers/uni/test-sign-in/").status_code == 400


def test_test_sign_in_reports_a_disallowed_domain(idp: FakeIdP, browser: APIClient) -> None:
    create(browser, allowed_domains=["other.edu"])
    r = browser.post(f"{BASE}/providers/uni/test-sign-in/")
    params = {k: v[0] for k, v in parse_qs(urlparse(r.json()["redirect_url"]).query).items()}
    idp.nonce, idp.challenge = params["nonce"], params["code_challenge"]
    browser.get("/api/v1/auth/oidc/uni/callback/", {"code": "the-code", "state": params["state"]})
    results = ProviderCheck.objects.get(kind="sign_in").results
    assert {r["check"]: r["outcome"] for r in results}["email_domain"] == "warn"
