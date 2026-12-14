"""Write use cases for versioned indicator definitions and append-only observations."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

from .models import (
    DefinitionStatus,
    IndicatorDefinition,
    IndicatorObservation,
    IndicatorObservationRevision,
    MeasurementType,
)

ADD_DEFINITION = "indicators.add_indicatordefinition"
CHANGE_DEFINITION = "indicators.change_indicatordefinition"
PUBLISH_DEFINITION = "indicators.publish_indicatordefinition"
ADD_OBSERVATION = "indicators.add_indicatorobservation"
CHANGE_OBSERVATION = "indicators.change_indicatorobservation"
_CALCULATED_COMPONENT_TYPES = {
    MeasurementType.PERCENTAGE,
    MeasurementType.RATE,
    MeasurementType.RATIO,
}


@transaction.atomic
def create_definition(*, data: dict[str, Any], actor: User) -> IndicatorDefinition:
    unit: OrganizationalUnit = data["responsible_unit"]
    require(actor, ADD_DEFINITION, unit)
    data = dict(data)
    nodes = data.pop("framework_nodes", None)
    definition = IndicatorDefinition(**data, created_by=actor)
    definition.full_clean()
    definition.save()
    if nodes:
        definition.framework_nodes.set(nodes)
    audit.record(
        actor=actor, action="create", entity=definition, changes=audit.snapshot(definition)
    )
    return definition


@transaction.atomic
def update_definition(
    *, definition_id: int, data: dict[str, Any], actor: User
) -> IndicatorDefinition:
    definition = (
        IndicatorDefinition.objects.select_for_update()
        .select_related("responsible_unit")
        .get(pk=definition_id)
    )
    require(actor, CHANGE_DEFINITION, definition.responsible_unit)
    if definition.status != DefinitionStatus.DRAFT:
        raise ValidationError(_("Only draft indicator definitions can be edited."))
    before = audit.snapshot(definition)
    for field in (
        "name",
        "definition",
        "dimension",
        "measurement_type",
        "unit",
        "frequency",
        "source",
        "population",
        "numerator_definition",
        "denominator_definition",
        "target",
        "purpose",
        "direction",
        "baseline_value",
        "baseline_period",
        "threshold_warning",
        "threshold_critical",
        "calculation_rules",
        "disaggregation",
        "responsible_person",
        "responsible_unit",
        "effective_from",
        "effective_until",
        "change_reason",
    ):
        if field in data:
            setattr(definition, field, data[field])
    if "framework_nodes" in data:
        definition.framework_nodes.set(data["framework_nodes"])
    if "responsible_unit" in data:
        require(actor, CHANGE_DEFINITION, data["responsible_unit"])
    definition.full_clean()
    definition.save()
    audit.record(
        actor=actor,
        action="update",
        entity=definition,
        changes=audit.diff(before, audit.snapshot(definition)),
    )
    return definition


@transaction.atomic
def new_definition_version(
    *, definition_id: int, change_reason: str, actor: User
) -> IndicatorDefinition:
    current = (
        IndicatorDefinition.objects.select_for_update()
        .select_related("responsible_unit")
        .get(pk=definition_id)
    )
    require(actor, CHANGE_DEFINITION, current.responsible_unit)
    if current.status != DefinitionStatus.PUBLISHED or not current.is_current:
        raise ValidationError(_("A new version can only start from the current published version."))
    if not change_reason.strip():
        raise ValidationError({"change_reason": _("Explain why a new version is needed.")})
    if IndicatorDefinition.objects.filter(code=current.code, version=current.version + 1).exists():
        raise ValidationError(
            _("A draft version already exists for this indicator; edit or retire it first.")
        )
    version = IndicatorDefinition(
        code=current.code,
        version=current.version + 1,
        name=current.name,
        definition=current.definition,
        dimension=current.dimension,
        measurement_type=current.measurement_type,
        unit=current.unit,
        frequency=current.frequency,
        source=current.source,
        population=current.population,
        numerator_definition=current.numerator_definition,
        denominator_definition=current.denominator_definition,
        target=current.target,
        purpose=current.purpose,
        direction=current.direction,
        baseline_value=current.baseline_value,
        baseline_period=current.baseline_period,
        threshold_warning=current.threshold_warning,
        threshold_critical=current.threshold_critical,
        calculation_rules=current.calculation_rules,
        disaggregation=current.disaggregation,
        responsible_person=current.responsible_person,
        responsible_unit=current.responsible_unit,
        effective_from=current.effective_from,
        effective_until=current.effective_until,
        change_reason=change_reason.strip(),
        created_by=actor,
    )
    version.full_clean()
    version.save()
    version.framework_nodes.set(current.framework_nodes.all())
    audit.record(
        actor=actor,
        action="indicator.new_version",
        entity=version,
        changes={"code": version.code, "version": version.version, "reason": change_reason.strip()},
    )
    return version


@transaction.atomic
def publish_definition(*, definition_id: int, actor: User) -> IndicatorDefinition:
    definition = (
        IndicatorDefinition.objects.select_for_update()
        .select_related("responsible_unit")
        .get(pk=definition_id)
    )
    require(actor, PUBLISH_DEFINITION, definition.responsible_unit)
    if definition.status != DefinitionStatus.DRAFT:
        raise ValidationError(_("Only a draft indicator definition can be published."))
    current = (
        IndicatorDefinition.objects.select_for_update()
        .filter(code=definition.code, is_current=True)
        .exclude(pk=definition.pk)
        .first()
    )
    if current is not None:
        if definition.effective_from <= current.effective_from:
            raise ValidationError(
                {"effective_from": _("A new version must start after the current version.")}
            )
        if definition.responsible_unit_id != current.responsible_unit_id:
            require(actor, PUBLISH_DEFINITION, definition.responsible_unit)
        IndicatorDefinition.objects.filter(pk=current.pk).update(
            status=DefinitionStatus.RETIRED, is_current=False
        )
    definition.status = DefinitionStatus.PUBLISHED
    definition.is_current = True
    definition.published_by = actor
    definition.published_at = timezone.now()
    definition.save(update_fields=["status", "is_current", "published_by", "published_at"])
    audit.record(
        actor=actor,
        action="indicator.publish",
        entity=definition,
        changes={"status": definition.status, "is_current": definition.is_current},
    )
    return definition


@transaction.atomic
def retire_definition(*, definition_id: int, actor: User) -> IndicatorDefinition:
    definition = (
        IndicatorDefinition.objects.select_for_update()
        .select_related("responsible_unit")
        .get(pk=definition_id)
    )
    require(actor, CHANGE_DEFINITION, definition.responsible_unit)
    if definition.status != DefinitionStatus.PUBLISHED or not definition.is_current:
        raise ValidationError(_("Only the current published definition can be retired."))
    IndicatorDefinition.objects.filter(pk=definition.pk).update(
        status=DefinitionStatus.RETIRED, is_current=False
    )
    audit.record(
        actor=actor,
        action="indicator.retire",
        entity=definition,
        changes={"status": DefinitionStatus.RETIRED, "is_current": False},
    )
    definition.status = DefinitionStatus.RETIRED
    definition.is_current = False
    return definition


def _measurement_values(
    definition: IndicatorDefinition, data: dict[str, Any]
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    measurement_type = MeasurementType(definition.measurement_type)
    if measurement_type == MeasurementType.QUALITATIVE:
        if not str(data.get("qualitative_value", "")).strip():
            raise ValidationError({"qualitative_value": _("Describe the qualitative result.")})
        if data.get("value") is not None or data.get("numerator") is not None:
            raise ValidationError({"value": _("A qualitative indicator has no numeric value.")})
        return None, None, None
    value: Decimal | None = data.get("value")
    numerator: Decimal | None = data.get("numerator")
    denominator: Decimal | None = data.get("denominator")
    if measurement_type in _CALCULATED_COMPONENT_TYPES:
        if value is not None:
            raise ValidationError({"value": _("Enter numerator and denominator, not a value.")})
        if numerator is None or denominator is None:
            raise ValidationError(
                {"numerator": _("This measurement needs both numerator and denominator.")}
            )
        if denominator <= 0:
            raise ValidationError({"denominator": _("The denominator must be greater than zero.")})
        multiplier = Decimal(100) if measurement_type == MeasurementType.PERCENTAGE else Decimal(1)
        value = (numerator * multiplier / denominator).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
    else:
        if value is None:
            raise ValidationError({"value": _("Enter a value for this measurement type.")})
        if numerator is not None or denominator is not None:
            raise ValidationError(
                {"numerator": _("This measurement type accepts a direct value only.")}
            )
    if measurement_type == MeasurementType.COUNT and value is not None and value < 0:
        raise ValidationError({"value": _("A count cannot be negative.")})
    return value, numerator, denominator


def _create_revision(
    *,
    observation: IndicatorObservation,
    data: dict[str, Any],
    actor: User,
    revision: int,
) -> IndicatorObservationRevision:
    value, numerator, denominator = _measurement_values(observation.definition, data)
    source = str(data.get("source", "")).strip()
    if not source:
        raise ValidationError({"source": _("Describe the source of this observation.")})
    row = IndicatorObservationRevision.objects.create(
        observation=observation,
        revision=revision,
        value=value,
        numerator=numerator,
        denominator=denominator,
        qualitative_value=str(data.get("qualitative_value", "")).strip(),
        source=source,
        notes=data.get("notes", "").strip(),
        created_by=actor,
    )
    audit.record(
        actor=actor,
        action="indicator.record_observation" if revision == 1 else "indicator.revise_observation",
        entity=row,
        changes={
            "observation": observation.pk,
            "revision": revision,
            "value": str(value) if value is not None else row.qualitative_value[:200],
            "source": row.source,
        },
    )
    return row


@transaction.atomic
def record_observation(
    *,
    definition_id: int,
    period: str,
    responsible_unit_id: int | None,
    data: dict[str, Any],
    actor: User,
) -> IndicatorObservation:
    definition = (
        IndicatorDefinition.objects.select_for_update()
        .select_related("responsible_unit")
        .get(pk=definition_id)
    )
    if definition.status != DefinitionStatus.PUBLISHED or not definition.is_current:
        raise ValidationError(_("Observations require a current published definition."))
    if not period.strip():
        raise ValidationError({"period": _("Enter the period this observation represents.")})
    unit = (
        OrganizationalUnit.objects.get(pk=responsible_unit_id)
        if responsible_unit_id is not None
        else definition.responsible_unit
    )
    if not unit.path.startswith(definition.responsible_unit.path):
        raise ValidationError({"responsible_unit": _("The unit is outside the indicator scope.")})
    if not unit.is_active:
        raise ValidationError({"responsible_unit": _("The responsible unit is inactive.")})
    require(actor, ADD_OBSERVATION, unit)
    try:
        with transaction.atomic():
            observation = IndicatorObservation.objects.create(
                definition=definition,
                period=period.strip(),
                responsible_unit=unit,
                created_by=actor,
            )
    except IntegrityError as exc:
        raise ValidationError(
            {"period": _("An observation already exists for this definition, period and unit.")}
        ) from exc
    _create_revision(observation=observation, data=data, actor=actor, revision=1)
    return observation


@transaction.atomic
def revise_observation(
    *, observation_id: int, data: dict[str, Any], actor: User
) -> IndicatorObservationRevision:
    observation = (
        IndicatorObservation.objects.select_for_update()
        .select_related("definition", "responsible_unit")
        .get(pk=observation_id)
    )
    require(actor, CHANGE_OBSERVATION, observation.responsible_unit)
    latest = observation.revisions.order_by("-revision").values_list("revision", flat=True).first()
    return _create_revision(
        observation=observation,
        data=data,
        actor=actor,
        revision=(latest or 0) + 1,
    )


def current_definition(code: str) -> IndicatorDefinition | None:
    """The current published version of an indicator, if there is one."""
    return IndicatorDefinition.objects.filter(
        code=code, status=DefinitionStatus.PUBLISHED, is_current=True
    ).first()


@transaction.atomic
def record_or_revise(
    *,
    definition_id: int,
    period: str,
    responsible_unit_id: int | None,
    data: dict[str, Any],
    actor: User,
) -> str:
    """Record an observation, or add a revision when the period and unit already have one.

    Used by other modules that feed indicators (dataset views). Returns "created", "revised" or
    "unchanged"; a value equal to the latest revision does not add a new one."""
    definition = IndicatorDefinition.objects.select_related("responsible_unit").get(
        pk=definition_id
    )
    unit_id = responsible_unit_id or definition.responsible_unit_id
    observation = IndicatorObservation.objects.filter(
        definition_id=definition_id, period=period.strip(), responsible_unit_id=unit_id
    ).first()
    if observation is None:
        record_observation(
            definition_id=definition_id,
            period=period,
            responsible_unit_id=unit_id,
            data=data,
            actor=actor,
        )
        return "created"
    latest = observation.revisions.order_by("-revision").first()
    value, numerator, denominator = _measurement_values(definition, data)
    qualitative = str(data.get("qualitative_value", "")).strip()
    if latest is not None and (
        latest.value,
        latest.numerator,
        latest.denominator,
        latest.qualitative_value,
    ) == (value, numerator, denominator, qualitative):
        return "unchanged"
    revise_observation(observation_id=observation.pk, data=data, actor=actor)
    return "revised"
