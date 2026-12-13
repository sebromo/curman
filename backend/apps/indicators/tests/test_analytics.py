"""Indicator trends, data validation, qualitative indicators and validated imports."""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.indicators import analytics, services
from apps.indicators.models import IndicatorObservation
from apps.indicators.tests.test_indicators import PERMISSIONS, published_definition
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db


@pytest.fixture
def coordinator(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("coord")
    grant(user, [*PERMISSIONS, "indicators.validate_indicatorobservation"], faculty)
    return user


def _record(definition: Any, actor: User, period: str, num: str, den: str) -> Any:
    return services.record_observation(
        definition_id=definition.pk,
        period=period,
        responsible_unit_id=None,
        data={"numerator": Decimal(num), "denominator": Decimal(den), "source": "SIS"},
        actor=actor,
    )


def test_trend_marks_definition_changes(coordinator: User, faculty: OrganizationalUnit) -> None:
    d1 = published_definition(faculty, coordinator)
    _record(d1, coordinator, "2024", "70", "100")
    d2 = services.new_definition_version(
        definition_id=d1.pk, change_reason="Nueva cohorte", actor=coordinator
    )
    services.update_definition(
        definition_id=d2.pk,
        data={"effective_from": datetime.date(2027, 1, 1)},
        actor=coordinator,
    )
    d2 = services.publish_definition(definition_id=d2.pk, actor=coordinator)
    _record(d2, coordinator, "2025", "80", "100")
    out = analytics.trend(definition=d2, actor=coordinator)
    assert [p["period"] for p in out["points"]] == ["2024", "2025"]
    assert [p["value"] for p in out["points"]] == ["70.0000", "80.0000"]
    assert out["definition_versions"] == [1, 2] and out["comparable"] is False
    assert out["target"] == "80.0000"


def test_validation_requires_another_person(
    coordinator: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
) -> None:
    d = published_definition(faculty, coordinator)
    obs = _record(d, coordinator, "2024", "70", "100")
    with pytest.raises(ValidationError):
        analytics.validate_observation(
            observation_id=obs.pk, decision="validated", actor=coordinator
        )
    checker = make_user("checker")
    grant(checker, ["indicators.validate_indicatorobservation"], faculty)
    with pytest.raises(ValidationError):
        analytics.validate_observation(observation_id=obs.pk, decision="rejected", actor=checker)
    analytics.validate_observation(observation_id=obs.pk, decision="validated", actor=checker)
    assert (
        analytics.trend(definition=d, actor=coordinator)["points"][0]["validation"] == "validated"
    )


def test_qualitative_indicator(coordinator: User, faculty: OrganizationalUnit) -> None:
    d = published_definition(
        faculty,
        coordinator,
        code="clima",
        measurement_type="qualitative",
        numerator_definition="",
        denominator_definition="",
        target=None,
    )
    with pytest.raises(ValidationError):
        services.record_observation(
            definition_id=d.pk,
            period="2025",
            responsible_unit_id=None,
            data={"value": Decimal("3"), "source": "Grupo focal"},
            actor=coordinator,
        )
    obs = services.record_observation(
        definition_id=d.pk,
        period="2025",
        responsible_unit_id=None,
        data={"qualitative_value": "Mejora percibida", "source": "Grupo focal"},
        actor=coordinator,
    )
    assert obs.revisions.get().value is None


CSV_OK = "period;unit_code;numerator;denominator;source\n2023;FAC;60;100;SIS\n2024;FAC;65;100;SIS\n"


def test_import_preview_then_apply_all_or_nothing(
    coordinator: User, faculty: OrganizationalUnit
) -> None:
    d = published_definition(faculty, coordinator)
    bad = analytics.preview_import(
        definition_id=d.pk,
        filename="x.csv",
        content=(CSV_OK + "2024;FAC;1;0;SIS\nbad;NOPE;1;1;\n").encode(),
        actor=coordinator,
    )
    lines = {e["line"] for e in bad.errors}
    assert lines == {4, 5}
    with pytest.raises(ValidationError):
        analytics.apply_import(import_id=bad.pk, actor=coordinator)
    assert not IndicatorObservation.objects.exists()
    good = analytics.preview_import(
        definition_id=d.pk, filename="x.csv", content=CSV_OK.encode(), actor=coordinator
    )
    assert good.errors == [] and not IndicatorObservation.objects.exists()
    applied = analytics.apply_import(import_id=good.pk, actor=coordinator)
    assert len(applied.created_observations) == 2
    with pytest.raises(ValidationError):
        analytics.apply_import(import_id=good.pk, actor=coordinator)
    again = analytics.preview_import(
        definition_id=d.pk, filename="x.csv", content=CSV_OK.encode(), actor=coordinator
    )
    assert len(again.errors) == 2  # duplicates of existing periods are refused in create mode
    revise = analytics.preview_import(
        definition_id=d.pk,
        filename="x.csv",
        content=CSV_OK.replace("65", "66").encode(),
        mode="revise",
        actor=coordinator,
    )
    analytics.apply_import(import_id=revise.pk, actor=coordinator)
    obs = IndicatorObservation.objects.get(period="2024")
    assert [r.value for r in obs.revisions.order_by("revision")] == [Decimal("65"), Decimal("66")]


def test_import_and_trend_api_respect_scope(
    coordinator: User,
    faculty: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[[User | None], APIClient],
) -> None:
    d = published_definition(faculty, coordinator)
    client = client_for(coordinator)
    res = client.post(
        "/api/v1/indicators/imports/upload/",
        {"definition": d.pk, "file": SimpleUploadedFile("a.csv", CSV_OK.encode())},
        format="multipart",
    )
    assert res.status_code == 201, res.content
    assert client.post(f"/api/v1/indicators/imports/{res.json()['id']}/apply/").status_code == 200
    assert len(client.get(f"/api/v1/indicators/definitions/{d.pk}/trend/").json()["points"]) == 2
    outsider = make_user("outsider")
    grant(outsider, PERMISSIONS, other_faculty)
    other = client_for(outsider)
    assert other.get(f"/api/v1/indicators/definitions/{d.pk}/trend/").status_code == 404
    with pytest.raises(PermissionDenied):
        analytics.trend(definition=d, actor=outsider)


def test_observation_list_reports_validation_without_extra_queries(
    coordinator: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    d = published_definition(faculty, coordinator)
    checker = make_user("checker")
    grant(checker, ["indicators.validate_indicatorobservation"], faculty)
    client = APIClient()
    client.force_authenticate(coordinator)

    def listing() -> tuple[int, list[str]]:
        with CaptureQueriesContext(connection) as ctx:
            body = client.get("/api/v1/indicators/observations/").json()
        return len(ctx.captured_queries), [r["data_quality"] for r in body["results"]]

    first = _record(d, coordinator, "2021", "70", "100")
    analytics.validate_observation(observation_id=first.pk, decision="validated", actor=checker)
    one, qualities = listing()
    assert qualities == ["validated"]
    for period in ("2022", "2023", "2024"):
        obs = _record(d, coordinator, period, "70", "100")
        analytics.validate_observation(observation_id=obs.pk, decision="validated", actor=checker)
    many, qualities = listing()
    assert qualities == ["validated"] * 4
    assert many == one
