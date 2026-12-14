"""People and their accounts managed together (`/api/v1/people/`, ADR 0003)."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APIClient

from apps.access_control.models import AccountActivation, Role, RoleAssignment, ScopeType
from apps.audit.models import AuditRecord
from apps.identity.models import User
from apps.organization.models import Appointment, Person

pytestmark = pytest.mark.django_db

URL = "/api/v1/people/"
PASSWORD = "A-strong-password-1"
NEW_PASSWORD = "Another-strong-pass-2"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()  # login lockout counters and provider metadata


@pytest.fixture
def institutional_admin(make_user: Callable[..., User]) -> User:
    """A non-superuser holding the seeded institutional administrator role."""
    call_command("seed_roles", verbosity=0)
    user = make_user("inst-admin")
    RoleAssignment.objects.create(
        user=user,
        role=Role.objects.get(code="institutional_admin"),
        scope_type=ScopeType.INSTITUTION,
    )
    return user


@pytest.fixture(params=["superuser", "institutional_admin"])
def manager(request: pytest.FixtureRequest, admin: User, institutional_admin: User) -> User:
    return admin if request.param == "superuser" else institutional_admin


def client(user: User | None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


def create(actor: User, **data: Any) -> Any:
    payload = {
        "first_name": "Ana",
        "last_name": "Pérez",
        "person_type": "teacher",
        "email": "ana@example.org",
        **data,
    }
    return client(actor).post(URL, payload, format="json")


def token_from_mail() -> str:
    match = re.search(r"#token=([\w-]+)", str(mail.outbox[-1].body))
    assert match is not None
    return match.group(1)


def login(username: str, password: str) -> Any:
    return APIClient().post(
        "/api/v1/auth/login/", {"username": username, "password": password}, format="json"
    )


def accept(token: str, password: str = NEW_PASSWORD) -> Any:
    return APIClient().post(
        "/api/v1/auth/invitation/accept/",
        {"token": token, "new_password": password},
        format="json",
    )


# --- Creation ---------------------------------------------------------------------------------


def test_person_without_account(manager: User) -> None:
    r = create(manager, email=" Ana@Example.org ")
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["account"] is None and body["email"] == "ana@example.org"
    assert body["email_verified"] is False and body["positions"] == []
    assert not User.objects.filter(username="ana@example.org").exists()


def test_email_is_required_and_valid(admin: User) -> None:
    assert create(admin, email="").status_code == 400
    assert create(admin, email="not-an-email").status_code == 400


def test_duplicate_email_is_refused(admin: User) -> None:
    assert create(admin).status_code == 201
    r = create(admin, email="ANA@example.org", first_name="Otra")
    assert r.status_code == 400 and "email" in r.json()


def test_person_with_account_is_pending_until_activated(manager: User) -> None:
    r = create(manager, create_account=True)
    assert r.status_code == 201, r.json()
    account = r.json()["account"]
    assert account["username"] == "ana@example.org" and account["status"] == "pending"
    assert account["activation"]["delivery_status"] == "sent"
    user = User.objects.get(username="ana@example.org")
    person = Person.objects.get(pk=r.json()["id"])
    assert person.user == user and not user.has_usable_password() and not user.is_active
    assert (user.first_name, user.last_name, user.email) == ("Ana", "Pérez", "ana@example.org")
    # A pending account cannot sign in, even with a password set by an administrator.
    client(manager).post(
        f"/api/v1/users/{user.pk}/set-password/", {"new_password": PASSWORD}, format="json"
    )
    assert login("ana@example.org", PASSWORD).status_code == 400

    # The owner activates it with the e-mailed link; the token is stored only as a hash.
    token = token_from_mail()
    assert not AccountActivation.objects.filter(token_hash=token).exists()
    assert token not in str(list(AuditRecord.objects.values_list("changes", "context")))
    assert accept(token).status_code == 204
    assert login("ana@example.org", NEW_PASSWORD).status_code == 200
    person.refresh_from_db()
    assert person.email_verified_at is not None
    listed = client(manager).get(URL, {"search": "Pérez"}).json()["results"]
    assert listed[0]["account"]["status"] == "active" and listed[0]["email_verified"] is True
    assert accept(token, PASSWORD).status_code == 400  # single use


def test_activation_link_expires(admin: User) -> None:
    create(admin, create_account=True)
    token = token_from_mail()
    AccountActivation.objects.update(
        created_at="1999-01-01T00:00:00Z", expires_at="2000-01-01T00:00:00Z"
    )
    assert accept(token).status_code == 400


def test_new_link_revokes_the_previous_one(admin: User) -> None:
    create(admin, create_account=True)
    first = token_from_mail()
    pk = User.objects.get(username="ana@example.org").pk
    assert client(admin).post(f"/api/v1/users/{pk}/resend-activation/").status_code == 200
    assert accept(first).status_code == 400
    assert accept(token_from_mail()).status_code == 204
    # Once active, no more activation links.
    assert client(admin).post(f"/api/v1/users/{pk}/resend-activation/").status_code == 400


def test_malformed_tokens_are_refused(admin: User) -> None:
    create(admin, create_account=True)
    for token in ("", "x" * 300, "not-a-token"):
        assert accept(token).status_code == 400


@override_settings(PASSWORD_RESET_ENABLED=False)
def test_without_email_the_status_says_so_and_the_operator_issues_a_link(
    admin: User, capsys: pytest.CaptureFixture[str]
) -> None:
    r = create(admin, create_account=True)
    assert r.status_code == 201
    assert r.json()["account"]["activation"]["delivery_status"] == "not_configured"
    assert mail.outbox == []
    call_command("issue_activation_link", "ana@example.org")
    link = capsys.readouterr().out.strip()
    assert "/accept-invitation#token=" in link
    assert accept(link.rpartition("=")[2]).status_code == 204


def test_failed_delivery_is_reported_not_hidden(admin: User, monkeypatch: Any) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise OSError("smtp down")

    monkeypatch.setattr("apps.access_control.accounts.send_mail", broken)
    r = create(admin, create_account=True)
    assert r.status_code == 201
    assert r.json()["account"]["activation"]["delivery_status"] == "failed"


def test_account_creation_is_all_or_nothing(admin: User, make_user: Any) -> None:
    taker = make_user("ana@example.org")
    Person.objects.filter(user=taker).update(email="other@example.org")
    r = create(admin, create_account=True)
    assert r.status_code == 400 and "email" in r.json()
    assert not Person.objects.filter(email="ana@example.org").exists()


def test_account_for_existing_person_never_a_second_one(admin: User) -> None:
    pk = create(admin).json()["id"]
    r = client(admin).post(f"{URL}{pk}/account/", {"preferred_language": "en"}, format="json")
    assert r.status_code == 200, r.json()
    assert r.json()["account"]["username"] == "ana@example.org"
    assert User.objects.get(username="ana@example.org").preferred_language == "en"
    assert client(admin).post(f"{URL}{pk}/account/", {}, format="json").status_code == 400
    assert User.objects.filter(username__startswith="ana").count() == 1


def test_inactive_person_gets_no_account(admin: User) -> None:
    pk = create(admin).json()["id"]
    client(admin).post(f"{URL}{pk}/deactivate/", {"reason": "Retiro"}, format="json")
    assert client(admin).post(f"{URL}{pk}/account/", {}, format="json").status_code == 400


def test_first_position_is_recorded_with_the_person(admin: User, make_unit: Any) -> None:
    unit = make_unit("U1")
    r = create(
        admin,
        appointment_unit=unit.pk,
        appointment_position="Docente",
        appointment_start_date="2026-01-01",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["positions"] == ["Docente — Unit U1"]
    assert Appointment.objects.filter(person_id=r.json()["id"], unit=unit).exists()


def test_position_needs_permission_over_its_unit(
    make_user: Any, grant: Any, make_unit: Any
) -> None:
    unit, other = make_unit("U1"), make_unit("U2")
    clerk = make_user("clerk")
    grant(clerk, ["organization.add_person", "organization.view_person"])
    grant(clerk, ["organization.add_appointment"], unit)
    r = create(
        clerk,
        appointment_unit=other.pk,
        appointment_position="Docente",
        appointment_start_date="2026-01-01",
    )
    assert r.status_code == 403
    assert not Person.objects.filter(email="ana@example.org").exists()


# --- Editing -----------------------------------------------------------------------------------


def test_email_change_keeps_ids_and_follows_policy(manager: User) -> None:
    r = create(manager, create_account=True)
    person_id, user_id = r.json()["id"], r.json()["account"]["id"]
    accept(token_from_mail())
    r = client(manager).patch(
        f"{URL}{person_id}/",
        {"first_name": "Ana María", "email": "Ana.Maria@example.org"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    assert r.json()["id"] == person_id and r.json()["account"]["id"] == user_id
    assert r.json()["account"]["username"] == "ana.maria@example.org"
    assert r.json()["email_verified"] is False
    user = User.objects.get(pk=user_id)
    assert (user.first_name, user.email) == ("Ana María", "ana.maria@example.org")
    record = AuditRecord.objects.get(action="organization.change_email")
    assert record.changes["email"] == ["ana@example.org", "ana.maria@example.org"]
    # A verification link goes to the new address and verifies only that address.
    assert mail.outbox[-1].to == ["ana.maria@example.org"]
    r = APIClient().post("/api/v1/auth/email/verify/", {"token": token_from_mail()}, format="json")
    assert r.status_code == 204
    assert Person.objects.get(pk=person_id).email_verified_at is not None


def test_person_with_account_keeps_an_email(admin: User) -> None:
    pk = create(admin, create_account=True).json()["id"]
    r = client(admin).patch(f"{URL}{pk}/", {"email": ""}, format="json")
    assert r.status_code == 400 and "email" in r.json()


def test_edit_cannot_take_another_accounts_username(admin: User, make_user: Any) -> None:
    make_user("taken@example.org")
    pk = create(admin, create_account=True).json()["id"]
    r = client(admin).patch(f"{URL}{pk}/", {"email": "taken@example.org"}, format="json")
    assert r.status_code == 400 and "email" in r.json()
    assert Person.objects.get(pk=pk).email == "ana@example.org"


def test_person_editor_without_account_administration(
    admin: User, make_user: Any, grant: Any
) -> None:
    pk = create(admin, create_account=True).json()["id"]
    editor = make_user("editor")
    grant(editor, ["organization.view_person", "organization.change_person"])
    r = client(editor).patch(f"{URL}{pk}/", {"email": "x@example.org"}, format="json")
    assert r.status_code == 403
    assert Person.objects.get(pk=pk).email == "ana@example.org"
    listed = client(editor).get(URL, {"search": "Pérez"}).json()["results"]
    assert listed[0]["account"] is None  # account details need identity.view_user
    other = create(admin, email="b@example.org").json()["id"]
    assert client(editor).post(f"{URL}{other}/account/", {}, format="json").status_code == 403


def test_unauthorized_calls_are_refused(admin: User, make_user: Any) -> None:
    pk = create(admin).json()["id"]
    nobody = make_user("nobody")
    assert client(None).get(URL).status_code == 403
    assert client(nobody).get(URL).status_code == 403
    assert create(nobody, email="z@example.org").status_code == 403
    assert client(nobody).patch(f"{URL}{pk}/", {"first_name": "X"}).status_code == 403
    assert client(nobody).post(f"{URL}{pk}/deactivate/", {"reason": "x"}).status_code == 403
    assert client(nobody).delete(f"{URL}{pk}/").status_code == 403


def test_institutional_admin_cannot_edit_a_superusers_person(
    admin: User, institutional_admin: User
) -> None:
    r = client(admin).post(
        f"{URL}from-account/",
        {"user": admin.pk, "person_type": "administrative", "email": "root@example.org"},
        format="json",
    )
    assert r.status_code == 201, r.json()
    pk = r.json()["id"]
    r = client(institutional_admin).patch(f"{URL}{pk}/", {"email": "x@example.org"}, format="json")
    assert r.status_code == 403
    r = client(institutional_admin).post(f"{URL}{pk}/deactivate/", {"reason": "x"}, format="json")
    assert r.status_code == 403


# --- Lifecycles ----------------------------------------------------------------------------------


def test_person_and_account_lifecycles_are_independent(manager: User) -> None:
    r = create(manager, create_account=True)
    pk, user_id = r.json()["id"], r.json()["account"]["id"]
    accept(token_from_mail(), PASSWORD)
    assert login("ana@example.org", PASSWORD).status_code == 200

    # Deactivating the person (reason required) blocks sign-in; the account status is kept.
    assert client(manager).post(f"{URL}{pk}/deactivate/", {}, format="json").status_code == 400
    r = client(manager).post(f"{URL}{pk}/deactivate/", {"reason": "Retiro"}, format="json")
    assert r.json()["is_active"] is False and r.json()["account"]["status"] == "active"
    assert login("ana@example.org", PASSWORD).status_code == 400
    assert AuditRecord.objects.get(action="organization.deactivate_person").context == "Retiro"

    # A suspension is not undone by reactivating the person.
    r = client(manager).post(
        f"/api/v1/users/{user_id}/suspend/", {"reason": "Licencia"}, format="json"
    )
    assert r.status_code == 200, r.json()
    r = client(manager).post(f"{URL}{pk}/activate/", {}, format="json")
    assert r.json()["is_active"] is True and r.json()["account"]["status"] == "suspended"
    assert login("ana@example.org", PASSWORD).status_code == 400
    client(manager).post(f"/api/v1/users/{user_id}/reactivate/", {}, format="json")
    assert login("ana@example.org", PASSWORD).status_code == 200


def test_person_deactivation_ends_their_session(admin: User) -> None:
    r = create(admin, create_account=True)
    accept(token_from_mail(), PASSWORD)
    browser = APIClient()
    signed_in = browser.post(
        "/api/v1/auth/login/", {"username": "ana@example.org", "password": PASSWORD}, format="json"
    )
    assert signed_in.status_code == 200
    assert browser.get("/api/v1/auth/session/").json()["authenticated"] is True
    client(admin).post(f"{URL}{r.json()['id']}/deactivate/", {"reason": "Retiro"}, format="json")
    assert browser.get("/api/v1/auth/session/").json()["authenticated"] is False


def test_cannot_deactivate_yourself(admin: User) -> None:
    pk = (
        client(admin)
        .post(
            f"{URL}from-account/",
            {"user": admin.pk, "person_type": "administrative", "email": "root@example.org"},
            format="json",
        )
        .json()["id"]
    )
    r = client(admin).post(f"{URL}{pk}/deactivate/", {"reason": "x"}, format="json")
    assert r.status_code == 400
    assert Person.objects.get(pk=pk).is_active


def test_only_people_without_history_or_account_are_deleted(manager: User, make_unit: Any) -> None:
    pk = create(manager).json()["id"]
    assert client(manager).delete(f"{URL}{pk}/").status_code == 204
    assert not Person.objects.filter(pk=pk).exists()
    assert AuditRecord.objects.filter(entity_type="organization.person", action="delete").exists()

    with_account = create(manager, create_account=True).json()["id"]
    assert client(manager).delete(f"{URL}{with_account}/").status_code == 400

    with_history = create(manager, email="b@example.org").json()["id"]
    Appointment.objects.create(
        person_id=with_history, unit=make_unit("U1"), position="Docente", start_date="2026-01-01"
    )
    assert client(manager).delete(f"{URL}{with_history}/").status_code == 400
    assert Person.objects.filter(pk__in=[with_account, with_history]).count() == 2


# --- Reconciliation ------------------------------------------------------------------------------


def test_accounts_without_person_are_listed_and_registered(admin: User) -> None:
    listed = client(admin).get("/api/v1/users/", {"without_person": "true"}).json()["results"]
    assert [u["username"] for u in listed] == ["admin"]
    r = client(admin).post(
        f"{URL}from-account/",
        {"user": admin.pk, "person_type": "administrative", "email": "Root@Example.org"},
        format="json",
    )
    assert r.status_code == 201 and r.json()["account"]["id"] == admin.pk
    admin.refresh_from_db()
    assert admin.email == "root@example.org"
    assert client(admin).get("/api/v1/users/", {"without_person": "true"}).json()["count"] == 0
    again = client(admin).post(
        f"{URL}from-account/", {"user": admin.pk, "person_type": "administrative"}, format="json"
    )
    assert again.status_code == 400


def test_reconcile_command_reports_but_never_links_by_email(
    admin: User, make_user: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    legacy = make_user("legacy", email="legacy@example.org")
    Person.objects.filter(user=legacy).delete()
    candidate = create(admin, email="legacy@example.org").json()["id"]
    call_command("reconcile_identities")
    out = capsys.readouterr().out
    assert f"account {legacy.pk} (legacy): no person" in out
    assert f"candidate person {candidate}" in out
    assert Person.objects.get(pk=candidate).user is None
    call_command("reconcile_identities", "--link", legacy.pk, candidate, "--actor", "admin")
    assert Person.objects.get(pk=candidate).user == legacy
