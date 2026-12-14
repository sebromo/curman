from typing import Any

import pytest
from conftest import account_with_person
from django.test import Client
from django.urls import reverse

from apps.identity.models import Language, User

pytestmark = pytest.mark.django_db

PASSWORD = "A-strong-password-1"


@pytest.fixture
def user() -> User:
    return account_with_person("ana", password=PASSWORD, first_name="Ana")


def csrf_client() -> tuple[Client, dict[str, str]]:
    """A client that enforces CSRF, like a browser, plus the header carrying its token."""
    client = Client(enforce_csrf_checks=True)
    client.get(reverse("auth-session"))
    return client, {"X-CSRFToken": client.cookies["csrftoken"].value}


def login(
    client: Client, headers: dict[str, str], password: str = PASSWORD, language: str | None = None
) -> Any:
    headers = {**headers, "Accept-Language": language} if language else headers
    return client.post(
        reverse("auth-login"),
        {"username": "ana", "password": password},
        content_type="application/json",
        headers=headers,
    )


def test_new_users_default_to_spanish(user: User) -> None:
    assert user.preferred_language == Language.SPANISH


def test_anonymous_session_sets_csrf_cookie() -> None:
    response = Client().get(reverse("auth-session"))
    assert response.status_code == 200
    assert response.json() == {"authenticated": False, "user": None}
    assert "csrftoken" in response.cookies


def test_login_requires_csrf_token(user: User) -> None:
    client = Client(enforce_csrf_checks=True)
    response = client.post(
        reverse("auth-login"),
        {"username": "ana", "password": PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 403


def test_login_and_logout_cycle(user: User) -> None:
    client, headers = csrf_client()
    response = login(client, headers)
    assert response.status_code == 200
    assert client.get(reverse("auth-session")).json()["user"]["username"] == "ana"

    # Django rotates the CSRF token on login, so the client must read the cookie again.
    headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
    assert (
        client.post(
            reverse("auth-logout"), content_type="application/json", headers=headers
        ).status_code
        == 204
    )
    assert client.get(reverse("auth-session")).json()["authenticated"] is False


def test_inactive_user_cannot_log_in(user: User) -> None:
    user.is_active = False
    user.save()
    client, headers = csrf_client()
    assert login(client, headers).status_code == 400


@pytest.mark.spanish_catalog
def test_login_error_follows_accept_language(user: User) -> None:
    client, headers = csrf_client()
    spanish = login(client, headers, password="wrong")
    english = login(client, headers, password="wrong", language="en")
    assert spanish.json()["detail"] == "El nombre de usuario o la contraseña son incorrectos."
    assert english.json()["detail"] == "The username or password is incorrect."


def test_logout_requires_authentication() -> None:
    assert Client().post(reverse("auth-logout"), content_type="application/json").status_code == 403


def test_language_endpoint_requires_authentication() -> None:
    response = Client().put(
        reverse("auth-language"), {"preferred_language": "en"}, content_type="application/json"
    )
    assert response.status_code == 403


def test_language_preference_is_persisted(user: User) -> None:
    client = Client()
    client.force_login(user)
    response = client.put(
        reverse("auth-language"), {"preferred_language": "en"}, content_type="application/json"
    )
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.preferred_language == Language.ENGLISH


def test_stored_preference_overrides_accept_language(user: User) -> None:
    user.preferred_language = Language.ENGLISH
    user.save()
    client = Client()
    client.force_login(user)
    response = client.put(
        reverse("auth-language"),
        {"preferred_language": "fr"},
        content_type="application/json",
        headers={"Accept-Language": "es"},
    )
    assert response.status_code == 400
    assert response["Content-Language"] == "en"
    assert "valid choice" in response.json()["preferred_language"][0]


def test_unsupported_language_is_rejected(user: User) -> None:
    client = Client()
    client.force_login(user)
    response = client.put(
        reverse("auth-language"), {"preferred_language": "fr"}, content_type="application/json"
    )
    assert response.status_code == 400
    user.refresh_from_db()
    assert user.preferred_language == Language.SPANISH
