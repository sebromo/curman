"""Institution profile, logo and academic periods."""

from collections.abc import Callable
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.identity.models import User
from apps.organization.models import AcademicPeriod, InstitutionProfile, OrganizationalUnit

pytestmark = pytest.mark.django_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def config_admin(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    u = make_user("config-admin")
    grant(
        u,
        [
            "organization.change_institutionprofile",
            "organization.view_academicperiod",
            "organization.add_academicperiod",
            "organization.change_academicperiod",
        ],
    )
    return u


def client_for(user: User | None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


def test_profile_is_public_and_empty_until_configured() -> None:
    assert client_for(None).get("/api/v1/organization/institution/").status_code == 204


def test_admin_configures_profile_and_it_is_audited(config_admin: User) -> None:
    r = client_for(config_admin).put(
        "/api/v1/organization/institution/",
        {"name": "Example University", "short_name": "Example U."},
        format="json",
    )
    assert r.status_code == 200, r.json()
    public = client_for(None).get("/api/v1/organization/institution/").json()
    assert public["short_name"] == "Example U." and public["has_logo"] is False
    assert AuditRecord.objects.filter(entity_type="organization.institutionprofile").exists()


@pytest.mark.parametrize(
    ("entered", "stored"),
    [
        ("www.example.edu.co", "https://www.example.edu.co"),
        (" example.edu ", "https://example.edu"),
        ("http://example.edu", "http://example.edu"),
        ("", ""),
    ],
)
def test_profile_website_assumes_https(config_admin: User, entered: str, stored: str) -> None:
    r = client_for(config_admin).put(
        "/api/v1/organization/institution/",
        {"name": "X", "website": entered},
        format="json",
    )
    assert r.status_code == 200, r.json()
    assert r.json()["website"] == stored


def test_profile_rejects_invalid_website(config_admin: User) -> None:
    r = client_for(config_admin).put(
        "/api/v1/organization/institution/",
        {"name": "X", "website": "not a url"},
        format="json",
    )
    assert r.status_code == 400


def test_profile_rejects_invalid_color(config_admin: User) -> None:
    r = client_for(config_admin).put(
        "/api/v1/organization/institution/",
        {"name": "X", "primary_color": "red"},
        format="json",
    )
    assert r.status_code == 400


def test_profile_change_requires_institution_scope(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> None:
    u = make_user("unit-config")
    grant(u, ["organization.change_institutionprofile"], faculty)
    r = client_for(u).put("/api/v1/organization/institution/", {"name": "X"}, format="json")
    assert r.status_code == 403
    assert (
        client_for(None).put("/api/v1/organization/institution/", {"name": "X"}).status_code == 403
    )


def test_single_profile_enforced_by_database() -> None:
    InstitutionProfile.objects.create(name="A")
    with pytest.raises(IntegrityError):
        InstitutionProfile.objects.create(name="B")


def test_logo_upload_checks_content(config_admin: User) -> None:
    c = client_for(config_admin)
    c.put("/api/v1/organization/institution/", {"name": "X"}, format="json")
    fake = SimpleUploadedFile("logo.png", b"<svg onload=alert(1)>", content_type="image/png")
    assert c.put("/api/v1/organization/institution/logo/", {"file": fake}).status_code == 400
    real = SimpleUploadedFile("logo.png", PNG, content_type="application/octet-stream")
    assert c.put("/api/v1/organization/institution/logo/", {"file": real}).status_code == 200
    r = client_for(None).get("/api/v1/organization/institution/logo/")
    assert r.status_code == 200 and r["Content-Type"] == "image/png"
    assert c.delete("/api/v1/organization/institution/logo/").status_code == 204
    assert client_for(None).get("/api/v1/organization/institution/logo/").status_code == 404


def test_periods_and_single_current(config_admin: User) -> None:
    c = client_for(config_admin)
    a = c.post(
        "/api/v1/organization/periods/",
        {"code": "2026-1", "name": "2026-1", "start_date": "2026-01-20", "end_date": "2026-06-15"},
        format="json",
    ).json()
    b = c.post(
        "/api/v1/organization/periods/",
        {"code": "2026-2", "name": "2026-2", "start_date": "2026-07-20", "end_date": "2026-12-05"},
        format="json",
    ).json()
    c.post(f"/api/v1/organization/periods/{a['id']}/make-current/")
    c.post(f"/api/v1/organization/periods/{b['id']}/make-current/")
    assert list(AcademicPeriod.objects.filter(is_current=True).values_list("code", flat=True)) == [
        "2026-2"
    ]


def test_period_dates_must_be_ordered(config_admin: User) -> None:
    r = client_for(config_admin).post(
        "/api/v1/organization/periods/",
        {"code": "bad", "name": "bad", "start_date": "2026-06-01", "end_date": "2026-01-01"},
        format="json",
    )
    assert r.status_code == 400
