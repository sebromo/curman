"""Indicator definitions, access control, and append-only observation behavior."""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.indicators import services
from apps.indicators.models import (
    DefinitionStatus,
    IndicatorDefinition,
    IndicatorObservationRevision,
)
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db

PERMISSIONS = [
    "indicators.view_indicatordefinition",
    "indicators.add_indicatordefinition",
    "indicators.change_indicatordefinition",
    "indicators.publish_indicatordefinition",
    "indicators.view_indicatorobservation",
    "indicators.add_indicatorobservation",
    "indicators.change_indicatorobservation",
]


@pytest.fixture
def coordinator(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
) -> User:
    user = make_user("indicator-coordinator")
    grant(user, PERMISSIONS, faculty)
    return user


def definition_data(unit: OrganizationalUnit, **overrides: Any) -> dict[str, Any]:
    return {
        "code": "completion-rate",
        "name": "Completion rate",
        "definition": "Share of the cohort completing the period.",
        "dimension": "Academic outcomes",
        "measurement_type": "percentage",
        "unit": "%",
        "frequency": "annual",
        "source": "Academic information system",
        "population": "Students enrolled at the start of the period",
        "numerator_definition": "Students who completed",
        "denominator_definition": "Students enrolled at the start",
        "target": Decimal("80.0000"),
        "responsible_unit": unit,
        "effective_from": datetime.date(2026, 1, 1),
        **overrides,
    }


def published_definition(
    unit: OrganizationalUnit, actor: User, **overrides: Any
) -> IndicatorDefinition:
    definition = services.create_definition(data=definition_data(unit, **overrides), actor=actor)
    return services.publish_definition(definition_id=definition.pk, actor=actor)


def test_published_definitions_are_versioned_and_immutable(
    coordinator: User, faculty: OrganizationalUnit
) -> None:
    original = published_definition(faculty, coordinator)
    draft = services.new_definition_version(
        definition_id=original.pk, change_reason="Updated methodology", actor=coordinator
    )
    services.update_definition(
        definition_id=draft.pk,
        data={"effective_from": datetime.date(2027, 1, 1)},
        actor=coordinator,
    )

    with pytest.raises(ValidationError):
        services.update_definition(
            definition_id=original.pk, data={"name": "Changed"}, actor=coordinator
        )

    current = services.publish_definition(definition_id=draft.pk, actor=coordinator)
    original.refresh_from_db()
    assert current.version == 2
    assert current.is_current and current.status == DefinitionStatus.PUBLISHED
    assert original.status == DefinitionStatus.RETIRED and not original.is_current


def test_calculated_observations_keep_a_revision_history(
    coordinator: User, faculty: OrganizationalUnit
) -> None:
    definition = published_definition(faculty, coordinator)
    observation = services.record_observation(
        definition_id=definition.pk,
        period="2026",
        responsible_unit_id=None,
        data={
            "numerator": Decimal("75"),
            "denominator": Decimal("100"),
            "source": "Annual report",
            "notes": "",
        },
        actor=coordinator,
    )
    services.revise_observation(
        observation_id=observation.pk,
        data={
            "numerator": Decimal("80"),
            "denominator": Decimal("100"),
            "source": "Corrected annual report",
            "notes": "Validated by the academic office",
        },
        actor=coordinator,
    )

    revisions = list(
        IndicatorObservationRevision.objects.filter(observation=observation).order_by("revision")
    )
    assert [row.value for row in revisions] == [Decimal("75.0000"), Decimal("80.0000")]
    assert [row.revision for row in revisions] == [1, 2]
    with pytest.raises(ValidationError):
        observation.delete()


def test_observation_rejects_zero_denominator_and_duplicate_period(
    coordinator: User, faculty: OrganizationalUnit
) -> None:
    definition = published_definition(faculty, coordinator)
    with pytest.raises(ValidationError):
        services.record_observation(
            definition_id=definition.pk,
            period="2026",
            responsible_unit_id=None,
            data={
                "numerator": Decimal("1"),
                "denominator": Decimal("0"),
                "source": "Annual report",
            },
            actor=coordinator,
        )

    services.record_observation(
        definition_id=definition.pk,
        period="2026",
        responsible_unit_id=None,
        data={
            "numerator": Decimal("1"),
            "denominator": Decimal("2"),
            "source": "Annual report",
        },
        actor=coordinator,
    )
    with pytest.raises(ValidationError):
        services.record_observation(
            definition_id=definition.pk,
            period="2026",
            responsible_unit_id=None,
            data={
                "numerator": Decimal("1"),
                "denominator": Decimal("2"),
                "source": "Duplicate report",
            },
            actor=coordinator,
        )


def test_scoped_permissions_prevent_out_of_scope_definition(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
) -> None:
    outsider = make_user("indicator-outsider")
    grant(outsider, PERMISSIONS, other_faculty)
    with pytest.raises(PermissionDenied):
        services.create_definition(data=definition_data(faculty), actor=outsider)


def test_definition_and_observation_api(
    client_for: Callable[[User | None], APIClient],
    coordinator: User,
    faculty: OrganizationalUnit,
) -> None:
    client = client_for(coordinator)
    payload = definition_data(faculty)
    payload["responsible_unit"] = faculty.pk
    response = client.post("/api/v1/indicators/definitions/", payload, format="json")
    assert response.status_code == 201, response.json()
    definition_id = response.json()["id"]

    response = client.post(
        f"/api/v1/indicators/definitions/{definition_id}/publish/", {}, format="json"
    )
    assert response.status_code == 200, response.json()
    assert response.json()["is_current"] is True

    observation_response = client.post(
        "/api/v1/indicators/observations/",
        {
            "definition": definition_id,
            "period": "2026",
            "numerator": "24",
            "denominator": "30",
            "source": "Annual report",
        },
        format="json",
    )
    assert observation_response.status_code == 201, observation_response.json()
    assert observation_response.json()["latest_revision"]["value"] == "80.0000"

    assert client.get("/api/v1/indicators/observations/").json()["count"] == 1
    observation_id = observation_response.json()["id"]
    revised = client.post(
        f"/api/v1/indicators/observations/{observation_id}/revise/",
        {
            "numerator": "27",
            "denominator": "30",
            "source": "Corrected annual report",
        },
        format="json",
    )
    assert revised.status_code == 200, revised.json()
    assert revised.json()["latest_revision"]["value"] == "90.0000"

    revisions = client.get(
        f"/api/v1/indicators/observations/{observation_id}/revisions/?limit=10&offset=0"
    )
    assert revisions.json()["count"] == 2
