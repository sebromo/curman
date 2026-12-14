"""Threshold alerts on validated indicator values.

When a second person validates a value, it is compared with the definition's warning and
critical thresholds. The level is stored on the validation record (append-only, so the alert
stays as it was judged at the time) and the responsible person and the people who manage
indicators for the unit are notified.

How a threshold is read depends on the definition's direction:

* higher is better: the value is at or below the threshold;
* lower is better: the value is at or above the threshold;
* within a target range: the distance between the value and the target is at least the
  threshold (thresholds are tolerances around the target);
* not applicable, qualitative values or no thresholds: no alert.
"""

from decimal import Decimal

from django.db.models import Q
from django.utils.translation import gettext_lazy

from apps.access_control.models import RoleAssignment, ScopeType
from apps.identity.models import User
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors

from .models import AlertLevel, Direction, IndicatorDefinition, IndicatorObservation

MANAGE_INDICATORS = ("indicators", "change_indicatordefinition")


def _breaches(definition: IndicatorDefinition, value: Decimal, threshold: Decimal | None) -> bool:
    if threshold is None:
        return False
    if definition.direction == Direction.HIGHER_IS_BETTER:
        return value <= threshold
    if definition.direction == Direction.LOWER_IS_BETTER:
        return value >= threshold
    if definition.direction == Direction.TARGET_RANGE and definition.target is not None:
        return abs(value - definition.target) >= threshold
    return False


def level_for(definition: IndicatorDefinition, value: Decimal | None) -> str:
    """The alert level of one value against the definition's thresholds."""
    if value is None:
        return AlertLevel.NONE
    if _breaches(definition, value, definition.threshold_critical):
        return AlertLevel.CRITICAL
    if _breaches(definition, value, definition.threshold_warning):
        return AlertLevel.WARNING
    return AlertLevel.NONE


def recipients(observation: IndicatorObservation) -> list[User]:
    """The definition's responsible person and the active people whose role lets them manage
    indicators for the observation's unit (granted on that unit, one of its parents, or the
    whole institution)."""
    unit = observation.responsible_unit
    ancestor_ids = [int(p) for p in unit.path.strip("/").split("/") if p]
    app_label, codename = MANAGE_INDICATORS
    managers = (
        RoleAssignment.objects.active()
        .filter(
            role__permissions__content_type__app_label=app_label,
            role__permissions__codename=codename,
        )
        .filter(Q(scope_type=ScopeType.INSTITUTION) | Q(scope_unit_id__in=ancestor_ids))
        .values_list("user_id", flat=True)
    )
    user_ids = set(managers)
    person_id = observation.definition.responsible_person_id
    if person_id is not None:
        user_ids.update(org_selectors.users_for_person(person_id))
    return list(User.objects.filter(pk__in=user_ids, is_active=True))


def notify(observation: IndicatorObservation, value: Decimal, level: str, actor: User) -> None:
    definition = observation.definition
    if level == AlertLevel.CRITICAL:
        title = gettext_lazy("Critical indicator value: %(code)s %(period)s")
    else:
        title = gettext_lazy("Indicator value needs attention: %(code)s %(period)s")
    body = gettext_lazy(
        "%(name)s (%(unit)s) is %(value)s in %(period)s. Target: %(target)s; warning "
        "threshold: %(warning)s; critical threshold: %(critical)s."
    )
    params = {
        "code": definition.code,
        "name": definition.name,
        "unit": str(observation.responsible_unit),
        "period": observation.period,
        "value": value.normalize(),
        "target": "—" if definition.target is None else definition.target.normalize(),
        "warning": "—"
        if definition.threshold_warning is None
        else definition.threshold_warning.normalize(),
        "critical": "—"
        if definition.threshold_critical is None
        else definition.threshold_critical.normalize(),
    }
    notifications.notify(
        recipients=[u for u in recipients(observation) if u.pk != actor.pk],
        kind="indicator_alert",
        title=_Formatted(title, params),
        body=_Formatted(body, params),
        link="/indicators",
        entity=observation,
        dedupe_key=f"indicator-alert:{observation.pk}:{level}:{value}",
    )


class _Formatted:
    """A lazy message with its parameters, rendered in each recipient's language."""

    def __init__(self, message: object, params: dict[str, object]) -> None:
        self.message, self.params = message, params

    def __str__(self) -> str:
        return str(self.message) % self.params
