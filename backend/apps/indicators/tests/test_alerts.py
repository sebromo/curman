"""Threshold alerts raised when an indicator value is validated."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from apps.identity.models import User
from apps.indicators import alerts, analytics, services
from apps.indicators.models import AlertLevel, Direction, IndicatorDefinition
from apps.indicators.tests.test_indicators import PERMISSIONS, published_definition
from apps.notifications.models import Notification
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db


def _definition(direction: str, target: str | None, warning: str, critical: str) -> Any:
    return IndicatorDefinition(
        direction=direction,
        target=None if target is None else Decimal(target),
        threshold_warning=Decimal(warning),
        threshold_critical=Decimal(critical),
    )


@pytest.mark.parametrize(
    ("direction", "target", "value", "expected"),
    [
        # Dropout: lower is better, warning from 12 %, critical from 15 %.
        (Direction.LOWER_IS_BETTER, "10", "9", AlertLevel.NONE),
        (Direction.LOWER_IS_BETTER, "10", "12", AlertLevel.WARNING),
        (Direction.LOWER_IS_BETTER, "10", "15", AlertLevel.CRITICAL),
        # Graduation: higher is better, warning at 15 or below, critical at 12 or below.
        (Direction.HIGHER_IS_BETTER, "20", "16", AlertLevel.NONE),
        (Direction.HIGHER_IS_BETTER, "20", "14", AlertLevel.WARNING),
        (Direction.HIGHER_IS_BETTER, "20", "3", AlertLevel.CRITICAL),
        # Range: thresholds are tolerances around the target.
        (Direction.TARGET_RANGE, "50", "61", AlertLevel.NONE),
        (Direction.TARGET_RANGE, "50", "38", AlertLevel.WARNING),
        (Direction.TARGET_RANGE, "50", "66", AlertLevel.CRITICAL),
        (Direction.TARGET_RANGE, None, "99", AlertLevel.NONE),
        (Direction.NOT_APPLICABLE, "10", "99", AlertLevel.NONE),
    ],
)
def test_level_follows_direction(
    direction: str, target: str | None, value: str, expected: str
) -> None:
    if direction == Direction.HIGHER_IS_BETTER:
        definition = _definition(direction, target, "15", "12")
    else:
        definition = _definition(direction, target, "12", "15")
    assert alerts.level_for(definition, Decimal(value)) == expected


def test_no_value_or_no_thresholds_means_no_alert() -> None:
    definition = IndicatorDefinition(direction=Direction.LOWER_IS_BETTER)
    assert alerts.level_for(definition, Decimal("99")) == AlertLevel.NONE
    assert alerts.level_for(_definition("lower", "10", "12", "15"), None) == AlertLevel.NONE


def test_validated_value_over_threshold_notifies_responsible_people(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    dept: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
) -> None:
    coordinator = make_user("coord")
    grant(coordinator, PERMISSIONS, faculty)
    responsible = make_user("responsible")
    checker = make_user("checker")
    grant(checker, ["indicators.validate_indicatorobservation"], faculty)
    elsewhere = make_user("elsewhere")
    grant(elsewhere, PERMISSIONS, other_faculty)
    definition = published_definition(
        faculty,
        coordinator,
        code="dropout-rate",
        name="Dropout rate",
        target=Decimal("10"),
        direction=Direction.LOWER_IS_BETTER,
        threshold_warning=Decimal("12"),
        threshold_critical=Decimal("15"),
        responsible_person=responsible.person,
    )
    observation = services.record_observation(
        definition_id=definition.pk,
        period="2026-1",
        responsible_unit_id=dept.pk,
        data={"numerator": Decimal("15"), "denominator": Decimal("100"), "source": "Registry"},
        actor=coordinator,
    )

    row = analytics.validate_observation(
        observation_id=observation.pk, decision="validated", actor=checker
    )

    assert row.alert_level == AlertLevel.CRITICAL
    sent = Notification.objects.filter(kind="indicator_alert")
    assert {n.recipient.username for n in sent} == {"coord", "responsible"}
    assert all("dropout-rate 2026-1" in n.title and "15" in n.body for n in sent)
    point = analytics.trend(definition=definition, unit=dept, actor=coordinator)["points"][0]
    assert point["alert_level"] == AlertLevel.CRITICAL

    # Validating the same value again does not notify twice.
    analytics.validate_observation(
        observation_id=observation.pk, decision="validated", actor=checker
    )
    assert Notification.objects.filter(kind="indicator_alert").count() == 2


def test_rejection_and_values_within_thresholds_raise_nothing(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> None:
    coordinator = make_user("coord")
    grant(coordinator, PERMISSIONS, faculty)
    checker = make_user("checker")
    grant(checker, ["indicators.validate_indicatorobservation"], faculty)
    definition = published_definition(
        faculty,
        coordinator,
        direction=Direction.LOWER_IS_BETTER,
        threshold_warning=Decimal("12"),
        threshold_critical=Decimal("15"),
    )
    observation = services.record_observation(
        definition_id=definition.pk,
        period="2026",
        responsible_unit_id=None,
        data={"numerator": Decimal("20"), "denominator": Decimal("100"), "source": "Registry"},
        actor=coordinator,
    )
    rejected = analytics.validate_observation(
        observation_id=observation.pk, decision="rejected", actor=checker, notes="Wrong cohort"
    )
    assert rejected.alert_level == ""
    services.revise_observation(
        observation_id=observation.pk,
        data={"numerator": Decimal("9"), "denominator": Decimal("100"), "source": "Registry"},
        actor=coordinator,
    )
    ok = analytics.validate_observation(
        observation_id=observation.pk, decision="validated", actor=checker
    )
    assert ok.alert_level == AlertLevel.NONE
    assert not Notification.objects.filter(kind="indicator_alert").exists()
