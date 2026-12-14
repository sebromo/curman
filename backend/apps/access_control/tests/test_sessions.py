"""Session lifetime: idle timeout and absolute lifetime after authentication."""

import time
from typing import Any

import pytest
from conftest import account_with_person
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from apps.identity.middleware import AUTHENTICATED_AT
from apps.identity.models import User

pytestmark = pytest.mark.django_db

PASSWORD = "A-strong-password-1"
SESSION = "/api/v1/auth/session/"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()


@pytest.fixture
def ana() -> User:
    return account_with_person("ana", password=PASSWORD)


class Clock:
    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr("apps.identity.middleware.time.time", fake)
    return fake


def signed_in(username: str = "ana") -> APIClient:
    client = APIClient()
    response = client.post(
        "/api/v1/auth/login/", {"username": username, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 200
    return client


def authenticated(client: APIClient) -> bool:
    return bool(client.get(SESSION).json()["authenticated"])


def started_at(client: APIClient) -> Any:
    return client.session.get(AUTHENTICATED_AT)


def test_idle_timeout_is_renewed_by_activity(ana: User) -> None:
    # Django ends a session SESSION_COOKIE_AGE seconds after it was last saved; saving on every
    # request makes that an idle timeout.
    assert settings.SESSION_SAVE_EVERY_REQUEST is True
    client = signed_in()
    authenticated(client)
    assert client.session.get_expiry_age() == settings.SESSION_COOKIE_AGE


@override_settings(SESSION_ABSOLUTE_SECONDS=3600)
def test_session_ends_after_absolute_lifetime_despite_activity(ana: User, clock: Clock) -> None:
    client = signed_in()
    start = started_at(client)
    assert start == int(clock.now)
    for _ in range(6):  # steady activity never extends the absolute lifetime
        clock.now += 700
        assert authenticated(client) is (clock.now - start <= 3600)
    assert authenticated(client) is False
    assert AUTHENTICATED_AT not in client.session  # the session was flushed


@override_settings(SESSION_ABSOLUTE_SECONDS=3600)
def test_password_change_does_not_restart_the_clock(ana: User, clock: Clock) -> None:
    client = signed_in()
    start = started_at(client)
    clock.now += 1800
    response = client.post(
        "/api/v1/auth/password/",
        {"current_password": PASSWORD, "new_password": "Another-strong-pass-2"},
        format="json",
    )
    assert response.status_code == 204
    assert started_at(client) == start
    clock.now += 1801
    assert authenticated(client) is False


@override_settings(SESSION_ABSOLUTE_SECONDS=3600)
def test_new_login_starts_a_new_lifetime(ana: User, clock: Clock) -> None:
    client = signed_in()
    clock.now += 3000
    client.post("/api/v1/auth/login/", {"username": "ana", "password": PASSWORD}, format="json")
    assert started_at(client) == int(clock.now)
    clock.now += 3000
    assert authenticated(client) is True


@override_settings(SESSION_ABSOLUTE_SECONDS=3600)
def test_session_authenticated_elsewhere_starts_its_clock_when_first_seen(
    ana: User, clock: Clock
) -> None:
    client = APIClient()
    client.force_login(ana)  # like the Django admin login, which does not go through our view
    assert AUTHENTICATED_AT not in client.session
    assert authenticated(client) is True
    start = started_at(client)
    assert start == int(clock.now)
    clock.now += 1000
    assert authenticated(client) is True
    assert started_at(client) == start  # never reset by ordinary requests
    clock.now += 3000
    assert authenticated(client) is False


def test_deactivated_account_loses_its_session(ana: User) -> None:
    client = signed_in()
    User.objects.filter(pk=ana.pk).update(is_active=False, account_status="deactivated")
    assert authenticated(client) is False


def test_auth_options_expose_both_limits() -> None:
    body = APIClient().get("/api/v1/auth/options/").json()
    assert body["session_idle_seconds"] == settings.SESSION_COOKIE_AGE
    assert body["session_absolute_seconds"] == settings.SESSION_ABSOLUTE_SECONDS
