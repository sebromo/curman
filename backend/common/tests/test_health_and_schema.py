import pytest
from django.db import connection
from django.test import Client
from django.urls import reverse

from apps.identity.models import User


def test_liveness_needs_no_authentication_or_database() -> None:
    response = Client().get(reverse("health-live"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_checks_database() -> None:
    assert Client().get(reverse("health-ready")).json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_reports_unavailable_database(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_cursor(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database down")

    monkeypatch.setattr(connection, "cursor", broken_cursor)
    response = Client().get(reverse("health-ready"))
    assert response.status_code == 503
    assert "database down" not in response.content.decode()


@pytest.mark.django_db
def test_openapi_schema_is_restricted_to_administrators() -> None:
    assert Client().get(reverse("schema")).status_code in {401, 403}
    admin = User.objects.create_superuser("root", password="Another-strong-password-1")
    client = Client()
    client.force_login(admin)
    response = client.get(reverse("schema"))
    assert response.status_code == 200
    assert b"/api/v1/auth/login/" in response.content
