"""Login lockout, password change/reset, and user administration (API + services)."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from conftest import account_with_person
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit, Person

pytestmark = pytest.mark.django_db

PASSWORD = "A-strong-password-1"
NEW_PASSWORD = "Another-strong-pass-2"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


def login(client: APIClient, username: str, password: str) -> Any:
    return client.post(
        "/api/v1/auth/login/", {"username": username, "password": password}, format="json"
    )


@pytest.fixture
def ana() -> User:
    return account_with_person("ana", password=PASSWORD, email="ana@example.org")


# --- Login and lockout -------------------------------------------------------------------


def test_login_is_audited_without_password(ana: User) -> None:
    assert login(APIClient(), "ana", PASSWORD).status_code == 200
    record = AuditRecord.objects.get(action="login")
    assert record.actor == ana
    assert PASSWORD not in str(record.changes)


@override_settings(LOGIN_FAILURE_LIMIT=3)
def test_lockout_after_repeated_failures(ana: User) -> None:
    client = APIClient()
    for _ in range(3):
        assert login(client, "ana", "wrong").status_code == 400
    # Even the right password is refused while locked.
    assert login(client, "ana", PASSWORD).status_code == 429
    assert AuditRecord.objects.filter(action="login_failed").count() == 3
    assert AuditRecord.objects.filter(action="login_locked").exists()
    cache.clear()
    assert login(client, "ana", PASSWORD).status_code == 200


@override_settings(LOGIN_FAILURE_LIMIT=3)
def test_success_resets_failure_counter(ana: User) -> None:
    client = APIClient()
    login(client, "ana", "wrong")
    login(client, "ana", "wrong")
    assert login(client, "ana", PASSWORD).status_code == 200
    login(client, "ana", "wrong")
    login(client, "ana", "wrong")
    assert login(client, "ana", PASSWORD).status_code == 200


def test_inactive_user_cannot_login(ana: User) -> None:
    ana.is_active = False
    ana.save()
    assert login(APIClient(), "ana", PASSWORD).status_code == 400


def test_deactivation_ends_existing_session(ana: User) -> None:
    client = APIClient()
    login(client, "ana", PASSWORD)
    assert client.get("/api/v1/auth/session/").json()["authenticated"] is True
    User.objects.filter(pk=ana.pk).update(is_active=False, account_status="deactivated")
    assert client.get("/api/v1/auth/session/").json()["authenticated"] is False


# --- Password change ---------------------------------------------------------------------


def test_password_change_keeps_session(ana: User) -> None:
    client = APIClient()
    login(client, "ana", PASSWORD)
    r = client.post(
        "/api/v1/auth/password/",
        {"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        format="json",
    )
    assert r.status_code == 204
    assert client.get("/api/v1/auth/session/").json()["authenticated"] is True
    ana.refresh_from_db()
    assert ana.check_password(NEW_PASSWORD)


def test_password_change_rejects_wrong_current_and_weak_new(ana: User) -> None:
    client = APIClient()
    login(client, "ana", PASSWORD)
    r = client.post(
        "/api/v1/auth/password/",
        {"current_password": "nope", "new_password": NEW_PASSWORD},
        format="json",
    )
    assert r.status_code == 400 and "current_password" in r.json()
    r = client.post(
        "/api/v1/auth/password/",
        {"current_password": PASSWORD, "new_password": "123"},
        format="json",
    )
    assert r.status_code == 400


def test_password_change_requires_authentication() -> None:
    r = APIClient().post(
        "/api/v1/auth/password/", {"current_password": "a", "new_password": "b"}, format="json"
    )
    assert r.status_code == 403


# --- Password reset ----------------------------------------------------------------------


def _link_parts() -> tuple[str, str]:
    body = str(mail.outbox[-1].body)
    match = re.search(r"uid=([^&\s]+)&token=([^\s]+)", body)
    assert match
    return match.group(1), match.group(2)


def test_password_reset_flow(ana: User) -> None:
    client = APIClient()
    assert (
        client.post("/api/v1/auth/password-reset/", {"username": "ana"}, format="json").status_code
        == 204
    )
    assert mail.outbox[-1].to == ["ana@example.org"]
    uid, token = _link_parts()
    r = client.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": NEW_PASSWORD},
        format="json",
    )
    assert r.status_code == 204
    # The token is single-use: the password hash changed.
    r = client.post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": uid, "token": token, "new_password": "Yet-another-pass-3"},
        format="json",
    )
    assert r.status_code == 400
    assert login(client, "ana", NEW_PASSWORD).status_code == 200


def test_password_reset_does_not_reveal_unknown_users() -> None:
    r = APIClient().post("/api/v1/auth/password-reset/", {"username": "ghost"}, format="json")
    assert r.status_code == 204
    assert mail.outbox == []


def test_password_reset_rejects_garbage_token(ana: User) -> None:
    r = APIClient().post(
        "/api/v1/auth/password-reset/confirm/",
        {"uid": "!!", "token": "x", "new_password": NEW_PASSWORD},
        format="json",
    )
    assert r.status_code == 400


@override_settings(PASSWORD_RESET_ENABLED=False)
def test_password_reset_disabled_without_email(ana: User) -> None:
    r = APIClient().post("/api/v1/auth/password-reset/", {"username": "ana"}, format="json")
    assert r.status_code == 403
    assert APIClient().get("/api/v1/auth/options/").json()["password_reset_enabled"] is False


# --- User administration -----------------------------------------------------------------

USER_ADMIN = ["identity.view_user", "identity.add_user", "identity.change_user"]


@pytest.fixture
def user_admin(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    u = make_user("user-admin")
    grant(u, USER_ADMIN)
    return u


def client_for(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c


def test_accounts_are_not_created_or_edited_here(user_admin: User, ana: User) -> None:
    """Accounts are opened from their person and personal data is edited there (ADR 0003)."""
    c = client_for(user_admin)
    assert c.post("/api/v1/users/", {"username": "luis"}, format="json").status_code in (403, 405)
    r = c.patch(f"/api/v1/users/{ana.pk}/", {"last_name": "Pérez"}, format="json")
    assert r.status_code in (403, 405)
    assert not User.objects.filter(username="luis").exists()


def test_account_view_reads_personal_data_from_the_person(user_admin: User, ana: User) -> None:
    Person.objects.filter(user=ana).update(first_name="Ana María", last_name="Pérez")
    body = client_for(user_admin).get(f"/api/v1/users/{ana.pk}/").json()
    assert body["person"]["full_name"] == "Pérez, Ana María"
    assert body["status"] == "active" and body["is_superuser"] is False
    assert "first_name" not in body and "password" not in body


def test_unit_scoped_admin_cannot_change_accounts(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    ana: User,
) -> None:
    u = make_user("unit-user-admin")
    grant(u, USER_ADMIN, faculty)
    r = client_for(u).post(f"/api/v1/users/{ana.pk}/suspend/", {"reason": "x"}, format="json")
    assert r.status_code == 403


def test_user_without_permission_cannot_list(make_user: Callable[..., User]) -> None:
    assert client_for(make_user("nobody")).get("/api/v1/users/").status_code == 403


def test_suspend_needs_a_reason_and_blocks_sign_in(user_admin: User, ana: User) -> None:
    c = client_for(user_admin)
    assert c.post(f"/api/v1/users/{ana.pk}/suspend/", {}, format="json").status_code == 400
    r = c.post(f"/api/v1/users/{ana.pk}/suspend/", {"reason": "Licencia"}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    record = AuditRecord.objects.get(action="account.suspend")
    assert record.context == "Licencia"
    assert record.changes == {"account_status": ["active", "suspended"]}
    assert login(APIClient(), "ana", PASSWORD).status_code == 400
    r = c.post(f"/api/v1/users/{ana.pk}/reactivate/", {}, format="json")
    assert r.json()["status"] == "active"
    assert login(APIClient(), "ana", PASSWORD).status_code == 200


def test_invalid_transitions_are_refused(user_admin: User, ana: User) -> None:
    c = client_for(user_admin)
    assert c.post(f"/api/v1/users/{ana.pk}/reactivate/", {}, format="json").status_code == 400
    assert c.post(f"/api/v1/users/{ana.pk}/activate/", {}, format="json").status_code == 400
    c.post(f"/api/v1/users/{ana.pk}/deactivate/", {"reason": "Retiro"}, format="json")
    assert c.post(
        f"/api/v1/users/{ana.pk}/suspend/", {"reason": "x"}, format="json"
    ).status_code == (400)


def test_cannot_change_own_status(user_admin: User) -> None:
    r = client_for(user_admin).post(
        f"/api/v1/users/{user_admin.pk}/suspend/", {"reason": "x"}, format="json"
    )
    assert r.status_code == 400


def test_non_superuser_cannot_touch_superuser(user_admin: User) -> None:
    root = User.objects.create_superuser("root", password=PASSWORD)
    c = client_for(user_admin)
    for operation in ("suspend", "deactivate"):
        r = c.post(f"/api/v1/users/{root.pk}/{operation}/", {"reason": "x"}, format="json")
        assert r.status_code == 403
    assert (
        c.post(
            f"/api/v1/users/{root.pk}/set-password/", {"new_password": NEW_PASSWORD}, format="json"
        ).status_code
        == 403
    )
    root.refresh_from_db()
    assert root.account_status == "active" and root.is_superuser


def test_superuser_without_person_signs_in() -> None:
    User.objects.create_superuser("root", password=PASSWORD)
    assert login(APIClient(), "root", PASSWORD).status_code == 200


def test_admin_sets_password(user_admin: User, ana: User) -> None:
    r = client_for(user_admin).post(
        f"/api/v1/users/{ana.pk}/set-password/", {"new_password": NEW_PASSWORD}, format="json"
    )
    assert r.status_code == 204
    assert login(APIClient(), "ana", NEW_PASSWORD).status_code == 200
    assert AuditRecord.objects.filter(action="password_set_by_admin").exists()


def test_inactive_person_cannot_sign_in(ana: User) -> None:
    Person.objects.filter(user=ana).update(is_active=False)
    assert login(APIClient(), "ana", PASSWORD).status_code == 400


def test_account_without_person_cannot_sign_in(ana: User) -> None:
    Person.objects.filter(user=ana).update(user=None)
    assert login(APIClient(), "ana", PASSWORD).status_code == 400
    Person.objects.filter(email="ana@example.org").update(user=ana)  # restore for the end check


def test_email_login_is_case_insensitive(admin: User) -> None:
    pk = (
        client_for(admin)
        .post(
            "/api/v1/people/",
            {
                "first_name": "Eva",
                "last_name": "Ruiz",
                "person_type": "teacher",
                "email": "eva@example.org",
                "create_account": True,
            },
            format="json",
        )
        .json()["account"]["id"]
    )
    client_for(admin).post(
        f"/api/v1/users/{pk}/set-password/", {"new_password": PASSWORD}, format="json"
    )
    client_for(admin).post(f"/api/v1/users/{pk}/activate/", {}, format="json")
    assert login(APIClient(), "  EVA@Example.org ", PASSWORD).status_code == 200


def test_throttle_ignores_forged_forwarded_for() -> None:
    """Behind the bundled Nginx (one proxy), only the address Nginx appended counts."""
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory
    from rest_framework.throttling import ScopedRateThrottle

    factory = APIRequestFactory()

    def ident(forwarded: str) -> str:
        request = factory.post(
            "/api/v1/auth/login/", HTTP_X_FORWARDED_FOR=forwarded, REMOTE_ADDR="172.18.0.5"
        )
        return ScopedRateThrottle().get_ident(Request(request))

    assert ident("1.1.1.1, 203.0.113.7") == "203.0.113.7"
    assert ident("2.2.2.2, 203.0.113.7") == "203.0.113.7"


@override_settings(DEBUG=False)
def test_admin_is_not_routed_in_production() -> None:
    from importlib import reload

    from django.urls import clear_url_caches

    from config import urls

    try:
        reload(urls)
        clear_url_caches()
        assert APIClient().get("/admin/login/").status_code == 404
    finally:
        with override_settings(DEBUG=True):
            reload(urls)
            clear_url_caches()


def test_account_list_queries_do_not_grow_with_the_page(admin: User) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.access_control.accounts import issue_activation
    from apps.access_control.models import Role, RoleAssignment
    from apps.identity.models import ExternalIdentity

    role = Role.objects.create(code="reader", name="Reader")

    def add_accounts(start: int, count: int) -> None:
        for i in range(start, start + count):
            user = account_with_person(f"user{i:02d}", email=f"user{i}@example.org")
            RoleAssignment.objects.create(user=user, role=role)
            ExternalIdentity.objects.create(
                user=user, provider="oidc", issuer="https://idp.test", subject=f"s{i}"
            )
            issue_activation(user, purpose="activation", actor=admin, deliver=False)

    client = APIClient()
    client.force_authenticate(admin)

    def queries() -> int:
        with CaptureQueriesContext(connection) as ctx:
            res = client.get("/api/v1/users/?limit=50")
        assert res.status_code == 200
        return len(ctx.captured_queries)

    add_accounts(0, 3)
    few = queries()
    add_accounts(3, 12)
    assert queries() == few
