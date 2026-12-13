"""Status of the institution's foundational sections (GET /api/v1/organization/setup-status/)."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest

from apps.identity.models import User
from apps.module_registry import services as modules
from apps.organization.models import (
    AcademicPeriod,
    InstitutionProfile,
    OrganizationalUnit,
    UnitType,
)

URL = "/api/v1/organization/setup-status/"
pytestmark = pytest.mark.django_db


def by_code(response: Any) -> dict[str, dict[str, Any]]:
    assert response.status_code == 200
    return {row["code"]: row for row in response.json()}


def test_requires_authentication(client_for: Callable[..., Any]) -> None:
    assert client_for(None).get(URL).status_code == 403


def test_sections_are_listed_in_configuration_order_with_their_prerequisites(
    client_for: Callable[..., Any], admin: User
) -> None:
    rows = client_for(admin).get(URL).json()
    assert [r["code"] for r in rows] == [
        "institution",
        "unit_types",
        "units",
        "periods",
        "people",
        "committees",
    ]
    areas = {r["code"]: r for r in rows}
    assert areas["units"]["requires"] == ["unit_types"]
    assert areas["committees"]["requires"] == ["units"]
    assert {c for c, r in areas.items() if r["mandatory"]} == {
        "institution",
        "unit_types",
        "units",
        "periods",
    }


def test_new_institution_reports_every_section_missing(
    client_for: Callable[..., Any], admin: User
) -> None:
    areas = by_code(client_for(admin).get(URL))
    assert {r["status"] for r in areas.values()} == {"missing"}
    assert all(r["can_view"] and r["can_add"] for r in areas.values())
    assert areas["units"]["total"] == 0


def test_configured_sections_are_complete(
    client_for: Callable[..., Any], admin: User, faculty: OrganizationalUnit
) -> None:
    InstitutionProfile.objects.create(name="Institución de prueba")
    AcademicPeriod.objects.create(
        code="2026-1",
        name="2026-1",
        start_date=datetime.date(2026, 1, 15),
        end_date=datetime.date(2026, 6, 15),
    )
    areas = by_code(client_for(admin).get(URL))
    for code in ("institution", "unit_types", "units", "periods"):
        assert areas[code]["status"] == "complete", code
    assert areas["units"]["total"] == areas["units"]["active"] == 1
    assert areas["people"]["status"] == "missing"


def test_records_that_are_all_inactive_are_told_apart_from_missing_ones(
    client_for: Callable[..., Any], admin: User
) -> None:
    UnitType.objects.create(code="old", name="Antiguo", is_active=False)
    areas = by_code(client_for(admin).get(URL))
    assert areas["unit_types"]["status"] == "inactive_only"
    assert (areas["unit_types"]["total"], areas["unit_types"]["active"]) == (1, 0)


def test_sections_the_user_cannot_view_reveal_no_counts(
    client_for: Callable[..., Any], make_user: Callable[..., User], faculty: OrganizationalUnit
) -> None:
    areas = by_code(client_for(make_user("reader")).get(URL))
    for code in ("unit_types", "units", "periods", "people", "committees"):
        assert areas[code]["status"] == "no_permission"
        assert areas[code]["total"] is None and areas[code]["active"] is None
        assert areas[code]["can_add"] is False
    # The institution profile is public (it brands the sign-in page), but changing it is not.
    assert areas["institution"]["can_view"] is True
    assert areas["institution"]["can_add"] is False


def test_counts_are_limited_to_the_users_organizational_scope(
    client_for: Callable[..., Any],
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    dept: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
) -> None:
    user = make_user("scoped")
    grant(user, ["organization.view_organizationalunit"], unit=faculty)
    areas = by_code(client_for(user).get(URL))
    assert areas["units"]["total"] == 2  # FAC and DEP, not OTH
    assert areas["units"]["can_add"] is False


def test_status_does_not_depend_on_functional_modules(
    client_for: Callable[..., Any], admin: User, faculty: OrganizationalUnit
) -> None:
    for code in (
        "workspace",
        "governance",
        "surveys",
        "master_tables",
        "quality_processes",
        "learning_outcomes",
        "curriculum",
    ):
        modules.disable_module(code=code, actor=admin)
    client = client_for(admin)
    areas = by_code(client.get(URL))
    assert areas["units"]["status"] == "complete"
    # Core institutional data stays available while functional modules are off.
    assert client.get("/api/v1/organization/units/").status_code == 200
    assert OrganizationalUnit.objects.filter(pk=faculty.pk, is_active=True).exists()
