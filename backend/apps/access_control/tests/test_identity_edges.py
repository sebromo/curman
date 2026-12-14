"""Edge cases of the identity services, commands and OIDC flow (ADR 0003)."""

from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.access_control import accounts, oidc
from apps.access_control import people as people_services
from apps.access_control.models import AccountActivation, ActivationPurpose
from apps.access_control.tests.test_oidc import (
    ISSUER,
    PROVIDERS,
    FakeResponse,
    Provider,
    authorize_params,
    bind,
    callback,
    idp,
    signed_in,
    start,
)
from apps.audit.models import AuditRecord
from apps.identity.models import AccountStatus, ExternalIdentity, User
from apps.organization.models import Person

pytestmark = pytest.mark.django_db
__all__ = ["idp"]  # fixture used by the tests below

PASSWORD = "A-strong-password-1"


@pytest.fixture
def pending(admin: User) -> User:
    person, _activation = people_services.create_person(
        data={
            "first_name": "Eva",
            "last_name": "Ruiz",
            "person_type": "teacher",
            "email": "eva@example.org",
        },
        create_account=True,
        language=None,
        actor=admin,
    )
    assert person.user is not None
    return person.user


# --- Account services ------------------------------------------------------------------------


def test_activation_needs_an_email(make_user: Callable[..., User]) -> None:
    user = make_user("nomail")
    with pytest.raises(ValidationError):
        accounts.issue_activation(user, purpose=ActivationPurpose.ACTIVATION, actor=None)


def test_activation_links_only_for_pending_accounts(pending: User, admin: User) -> None:
    _activation, token = accounts.issue_activation(
        pending, purpose=ActivationPurpose.ACTIVATION, actor=admin, deliver=False
    )
    User.objects.filter(pk=pending.pk).update(
        account_status=AccountStatus.SUSPENDED, is_active=False
    )
    with pytest.raises(ValidationError):
        accounts.accept_invitation(token, PASSWORD)
    with pytest.raises(ValidationError):
        accounts.resend_activation(user=User.objects.get(pk=pending.pk), actor=admin)


def test_activation_with_identity_only_for_pending_accounts(pending: User, admin: User) -> None:
    _activation, token = accounts.issue_activation(
        pending, purpose=ActivationPurpose.ACTIVATION, actor=admin, deliver=False
    )
    User.objects.filter(pk=pending.pk).update(account_status="deactivated", is_active=False)
    with pytest.raises(ValidationError):
        accounts.activate_with_identity_hash(accounts.activation_hash(token), lambda user: None)


def test_email_verification_needs_the_same_address(pending: User, admin: User) -> None:
    _activation, token = accounts.issue_activation(
        pending, purpose=ActivationPurpose.EMAIL_VERIFICATION, actor=admin, deliver=False
    )
    Person.objects.filter(user=pending).update(email="other@example.org")
    with pytest.raises(ValidationError):
        accounts.verify_email(token)


def test_open_account_refuses_a_taken_username(admin: User, make_user: Any) -> None:
    make_user("eva@example.org")
    person = Person.objects.create(
        person_type="teacher", first_name="E", last_name="R", email="eva@example.org"
    )
    with pytest.raises(ValidationError):
        accounts.open_account(person=person, language=None, actor=admin)
    person.email = ""
    with pytest.raises(ValidationError):
        accounts.open_account(person=person, language=None, actor=admin)


def test_status_changes_are_checked(pending: User, admin: User) -> None:
    with pytest.raises(ValidationError):
        accounts.change_status(user=pending, action="explode", actor=admin)
    with pytest.raises(ValidationError):  # no password or identity yet
        accounts.change_status(user=pending, action="activate", actor=admin)
    accounts.change_status(user=pending, action="suspend", actor=admin, reason="Revisión")
    with pytest.raises(ValidationError):
        accounts.admin_set_password(user=pending, password=PASSWORD, actor=admin)
    # Reactivating an account that cannot sign in yet leaves it pending.
    user = accounts.change_status(user=pending, action="reactivate", actor=admin)
    assert user.account_status == AccountStatus.PENDING


# --- People services -----------------------------------------------------------------------------


def test_first_position_is_validated(admin: User, make_unit: Any) -> None:
    unit = make_unit("U1")
    data = {"first_name": "A", "last_name": "B", "person_type": "teacher", "email": "a@x.org"}
    cases = [
        {"unit": None, "position": "Docente", "start_date": "2026-01-01"},
        {"unit": unit.pk, "position": "", "start_date": "2026-01-01"},
    ]
    for appointment in cases:
        with pytest.raises(ValidationError):
            people_services.create_person(
                data=dict(data),
                create_account=False,
                language=None,
                actor=admin,
                appointment=appointment,
            )
    unit.is_active = False
    unit.save()
    with pytest.raises(ValidationError):
        people_services.create_person(
            data=dict(data),
            create_account=False,
            language=None,
            actor=admin,
            appointment={"unit": unit.pk, "position": "Docente", "start_date": "2026-01-01"},
        )
    assert not Person.objects.filter(email="a@x.org").exists()


def test_pending_account_gets_a_new_link_when_the_email_changes(pending: User, admin: User) -> None:
    from django.core import mail

    person = Person.objects.get(user=pending)
    people_services.update_person(
        person_id=person.pk, data={"email": "eva.ruiz@example.org"}, actor=admin
    )
    assert mail.outbox[-1].to == ["eva.ruiz@example.org"]
    assert "/accept-invitation#token=" in str(mail.outbox[-1].body)
    # Editing without changing the e-mail sends nothing.
    sent = len(mail.outbox)
    people_services.update_person(person_id=person.pk, data={"first_name": "Eva M."}, actor=admin)
    assert len(mail.outbox) == sent


def test_registering_an_account_holder_needs_an_email(admin: User) -> None:
    with pytest.raises(ValidationError):
        people_services.register_account_holder(
            user_id=admin.pk, person_type="administrative", email="", actor=admin
        )


# --- Commands ------------------------------------------------------------------------------------


def test_issue_activation_link_only_for_pending_accounts(make_user: Any) -> None:
    make_user("ana@example.org")
    with pytest.raises(CommandError):
        call_command("issue_activation_link", "ana@example.org")
    with pytest.raises(CommandError):
        call_command("issue_activation_link", "ghost@example.org")


def test_reconcile_reports_and_refuses_bad_links(
    admin: User, make_user: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    call_command("reconcile_identities")
    assert "Every non-superuser account belongs to a person." in capsys.readouterr().out
    ana = make_user("ana")
    with pytest.raises(CommandError):
        call_command("reconcile_identities", "--link", ana.pk, 999999, "--actor", "admin")
    with pytest.raises(CommandError):
        call_command("reconcile_identities", "--link", ana.pk, 1, "--actor", "ana")
    other = Person.objects.create(
        person_type="teacher", first_name="O", last_name="P", email="o@example.org"
    )
    # Ana already belongs to a person: the link is refused and reported plainly.
    with pytest.raises(CommandError):
        call_command("reconcile_identities", "--link", ana.pk, other.pk, "--actor", "admin")


def test_check_oidc_providers(idp: Provider, capsys: pytest.CaptureFixture[str]) -> None:
    call_command("check_oidc_providers")
    out = capsys.readouterr().out
    assert "inst: ok" in out and "/api/v1/auth/oidc/inst/callback/" in out
    record = AuditRecord.objects.get(action="oidc.provider_configuration")
    assert "client-secret-value" not in str(record.changes)
    call_command("check_oidc_providers")  # unchanged configuration: recorded once
    assert AuditRecord.objects.filter(action="oidc.provider_configuration").count() == 1


def test_check_oidc_providers_reports_failures(
    idp: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    from django.core.cache import cache

    cache.clear()
    monkeypatch.setattr(
        "apps.access_control.oidc.requests.get", lambda *a, **k: FakeResponse({}, 500)
    )
    with pytest.raises(CommandError):
        call_command("check_oidc_providers")


# --- OIDC ----------------------------------------------------------------------------------------


def test_disabled_and_incomplete_providers_are_not_offered() -> None:
    providers = {
        "off": {**PROVIDERS["inst"], "enabled": False},
        "bad": {**PROVIDERS["inst"], "client_id": ""},
    }
    with override_settings(OIDC_PROVIDERS=providers):
        assert oidc.providers() == {}


@pytest.mark.parametrize(
    "document",
    [
        {"issuer": "https://other.example"},
        {"authorization_endpoint": "http://idp.example.edu/authorize"},
        {"jwks_uri": None},
    ],
)
def test_untrustworthy_discovery_documents_are_refused(
    idp: Provider, monkeypatch: pytest.MonkeyPatch, document: dict[str, Any]
) -> None:
    original = idp.get

    def get(url: str, **kwargs: Any) -> FakeResponse:
        response = original(url, **kwargs)
        if url.endswith("openid-configuration"):
            body = {**response.json(), **document}
            return FakeResponse({k: v for k, v in body.items() if v is not None})
        return response

    monkeypatch.setattr("apps.access_control.oidc.requests.get", get)
    r = APIClient().get("/api/v1/auth/oidc/inst/login/")
    assert "oidc_error=unavailable" in r["Location"]


def test_invalid_key_set_is_unavailable(idp: Provider, monkeypatch: pytest.MonkeyPatch) -> None:
    original = idp.get

    def get(url: str, **kwargs: Any) -> FakeResponse:
        if url.endswith("/jwks"):
            return FakeResponse({"keys": [{"kty": "nonsense"}]})
        return original(url, **kwargs)

    monkeypatch.setattr("apps.access_control.oidc.requests.get", get)
    browser = APIClient()
    params = start(browser, idp)
    assert "oidc_error=unavailable" in callback(browser, params["state"])


def test_token_endpoint_errors(idp: Provider, make_user: Any, monkeypatch: Any) -> None:
    bind(make_user("ana"))
    browser = APIClient()
    params = start(browser, idp)
    monkeypatch.setattr(
        "apps.access_control.oidc.requests.post", lambda *a, **k: FakeResponse({"x": 1})
    )
    assert "oidc_error=failed" in callback(browser, params["state"])
    params = start(browser, idp)

    def broken(*args: Any, **kwargs: Any) -> FakeResponse:
        import requests

        raise requests.ConnectionError("down")

    monkeypatch.setattr("apps.access_control.oidc.requests.post", broken)
    assert "oidc_error=unavailable" in callback(browser, params["state"])


def test_client_secret_post(idp: Provider, make_user: Any) -> None:
    bind(make_user("ana"))
    providers = {"inst": {**PROVIDERS["inst"], "token_auth_method": "client_secret_post"}}
    with override_settings(OIDC_PROVIDERS=providers):
        browser = APIClient()
        params = start(browser, idp)
        callback(browser, params["state"])
    request = idp.token_requests[-1]
    assert request["auth"] is None and request["data"]["client_secret"] == "client-secret-value"
    assert signed_in(browser)


def test_callback_needs_a_code_and_the_right_provider(idp: Provider, make_user: Any) -> None:
    bind(make_user("ana"))
    browser = APIClient()
    params = start(browser, idp)
    r = browser.get("/api/v1/auth/oidc/inst/callback/", {"state": params["state"]})
    assert "oidc_error=" in r["Location"]
    params = start(browser, idp)
    providers = {**PROVIDERS, "other": {**PROVIDERS["inst"], "name": "Otro"}}
    with override_settings(OIDC_PROVIDERS=providers):
        r = browser.get(
            "/api/v1/auth/oidc/other/callback/", {"code": "the-code", "state": params["state"]}
        )
    assert "oidc_error=expired" in r["Location"]


def test_link_while_suspended_or_after_signing_out_is_refused(
    idp: Provider, make_user: Any
) -> None:
    ana = make_user("ana")
    browser = APIClient()
    browser.force_login(ana, backend="apps.access_control.backends.AccountBackend")
    started = browser.post("/api/v1/auth/oidc/inst/link/")
    params = authorize_params(idp, started.json()["redirect_url"])
    browser.post("/api/v1/auth/logout/")
    assert "oidc_error=" in callback(browser, params["state"])
    assert not ExternalIdentity.objects.exists()


def test_relinking_a_revoked_identity_reactivates_it(
    idp: Provider, admin: User, make_user: Any
) -> None:
    ana = make_user("ana")
    identity = bind(ana)
    oidc.revoke(identity_id=identity.pk, actor=admin)
    with pytest.raises(ValidationError):
        oidc.revoke(identity_id=identity.pk, actor=admin)
    oidc.admin_link(user=ana, provider_code="inst", subject="sub-123", actor=admin)
    identity.refresh_from_db()
    assert identity.status == "active" and identity.revoked_at is None
    # Registering it again changes nothing.
    oidc.admin_link(user=ana, provider_code="inst", subject="sub-123", actor=admin)
    assert ExternalIdentity.objects.count() == 1


def test_admin_link_is_validated(idp: Provider, admin: User, make_user: Any) -> None:
    ana = make_user("ana")
    with pytest.raises(ValidationError):
        oidc.admin_link(user=ana, provider_code="nope", subject="x", actor=admin)
    with pytest.raises(ValidationError):
        oidc.admin_link(user=ana, provider_code="inst", subject="  ", actor=admin)
    with pytest.raises(PermissionDenied):
        oidc.admin_link(user=ana, provider_code="inst", subject="x", actor=make_user("nobody"))


def test_activation_start_needs_a_valid_link(idp: Provider) -> None:
    r = APIClient().post("/api/v1/auth/oidc/nope/activate/", {"token": "abc"}, format="json")
    assert r.status_code == 400
    r = APIClient().post("/api/v1/auth/oidc/inst/activate/", {"token": "abc"}, format="json")
    assert r.status_code == 400


def test_activation_link_used_meanwhile_is_reported(idp: Provider, pending: User) -> None:
    _activation, token = accounts.issue_activation(
        pending, purpose=ActivationPurpose.ACTIVATION, actor=None, deliver=False
    )
    browser = APIClient()
    started = browser.post("/api/v1/auth/oidc/inst/activate/", {"token": token}, format="json")
    params = authorize_params(idp, started.json()["redirect_url"])
    AccountActivation.objects.update(revoked_at="2026-01-01T00:00:00Z")
    assert "oidc_error=expired" in callback(browser, params["state"])
    assert User.objects.get(pk=pending.pk).account_status == AccountStatus.PENDING


def test_issuer_is_normalized(idp: Provider) -> None:
    assert oidc.get_provider("inst").issuer == ISSUER
