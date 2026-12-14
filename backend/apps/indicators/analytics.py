"""Indicator trends, data validation and validated CSV imports."""

import csv
import hashlib
import io
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

from . import alerts, services
from .models import (
    AlertLevel,
    DefinitionStatus,
    ImportStatus,
    IndicatorDefinition,
    IndicatorObservation,
    IndicatorObservationRevision,
    ObservationImport,
    ObservationValidation,
    ValidationDecision,
)

PERM_VALIDATE = "indicators.validate_indicatorobservation"
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
COLUMNS = (
    "period",
    "unit_code",
    "value",
    "numerator",
    "denominator",
    "qualitative_value",
    "source",
    "notes",
)


def _latest_validation(revision: IndicatorObservationRevision) -> ObservationValidation | None:
    return max(revision.validations.all(), key=lambda v: (v.occurred_at, v.pk), default=None)


def trend(
    *, definition: IndicatorDefinition, actor: User, unit: OrganizationalUnit | None = None
) -> dict[str, Any]:
    """The series of one indicator code across periods. Points from different definition
    versions are marked, because a changed definition makes values not directly comparable."""
    target_unit = unit or definition.responsible_unit
    if not has_permission(actor, "indicators.view_indicatorobservation", target_unit):
        raise PermissionDenied
    observations = (
        IndicatorObservation.objects.filter(
            definition__code=definition.code, responsible_unit=target_unit
        )
        .select_related("definition", "responsible_unit")
        .prefetch_related("revisions__validations")
        .order_by("period")
    )
    points = []
    for obs in observations:
        revisions = sorted(obs.revisions.all(), key=lambda r: r.revision)
        latest = revisions[-1] if revisions else None
        if latest is None:
            continue
        check = _latest_validation(latest)
        points.append(
            {
                "observation": obs.pk,
                "period": obs.period,
                "value": None if latest.value is None else str(latest.value),
                "qualitative_value": latest.qualitative_value,
                "numerator": None if latest.numerator is None else str(latest.numerator),
                "denominator": None if latest.denominator is None else str(latest.denominator),
                "revisions": len(revisions),
                "validation": check.decision if check else "pending",
                "alert_level": check.alert_level if check else "",
                "definition_version": obs.definition.version,
                "data_source": latest.source,
            }
        )
    versions = sorted({int(obs.definition.version) for obs in observations})
    current = (
        IndicatorDefinition.objects.filter(code=definition.code, is_current=True).first()
        or definition
    )

    def dec(v: Decimal | None) -> str | None:
        return None if v is None else str(v)

    return {
        "code": definition.code,
        "name": current.name,
        "unit_label": str(target_unit),
        "measurement_type": current.measurement_type,
        "unit": current.unit,
        "direction": current.direction,
        "frequency": current.frequency,
        "target": dec(current.target),
        "baseline": dec(current.baseline_value),
        "baseline_period": current.baseline_period,
        "threshold_warning": dec(current.threshold_warning),
        "threshold_critical": dec(current.threshold_critical),
        "definition_versions": versions,
        "comparable": len(versions) <= 1,
        "points": points,
    }


@transaction.atomic
def validate_observation(
    *, observation_id: int, decision: str, actor: User, notes: str = ""
) -> ObservationValidation:
    observation = IndicatorObservation.objects.select_related("responsible_unit", "definition").get(
        pk=observation_id
    )
    require(actor, PERM_VALIDATE, observation.responsible_unit)
    if decision not in ValidationDecision.values:
        raise ValidationError({"decision": _("Choose validated or rejected.")})
    if decision == ValidationDecision.REJECTED and not notes.strip():
        raise ValidationError({"notes": _("Explain what must be corrected.")})
    latest = observation.revisions.order_by("-revision").first()
    if latest is None:
        raise ValidationError(_("The observation has no data."))
    if latest.created_by_id == actor.pk and not actor.is_superuser:
        raise ValidationError(_("Data cannot be validated by the person who recorded it."))
    level = ""
    if decision == ValidationDecision.VALIDATED:
        level = alerts.level_for(observation.definition, latest.value)
    row = ObservationValidation.objects.create(
        revision=latest, decision=decision, notes=notes.strip(), actor=actor, alert_level=level
    )
    audit.record(
        actor=actor,
        action="indicator.validate",
        entity=observation,
        changes={"revision": latest.revision, "decision": decision, "alert_level": level},
    )
    if level in (AlertLevel.WARNING, AlertLevel.CRITICAL) and latest.value is not None:
        alerts.notify(observation, latest.value, level, actor)
    return row


def _decimal(raw: str, field: str, errors: list[str]) -> Decimal | None:
    raw = (raw or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        errors.append(_("%(field)s is not a number.") % {"field": field})
        return None


def preview_import(
    *, definition_id: int, filename: str, content: bytes, actor: User, mode: str = "create"
) -> ObservationImport:
    """Parse and check a CSV without writing observations. Columns: period, unit_code, value,
    numerator, denominator, qualitative_value, source, notes. `mode`: create (new periods only)
    or revise (existing periods get a new revision)."""
    definition = IndicatorDefinition.objects.select_related("responsible_unit").get(
        pk=definition_id
    )
    require(actor, services.ADD_OBSERVATION, definition.responsible_unit)
    if definition.status != DefinitionStatus.PUBLISHED or not definition.is_current:
        raise ValidationError(_("Observations require a current published definition."))
    if len(content) > MAX_IMPORT_BYTES:
        raise ValidationError(_("The file is too large."))
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError(_("The file must be UTF-8 text.")) from exc
    sample = text[:2048]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    header = [h.strip() for h in reader.fieldnames or []]
    missing = {"period", "source"} - set(header)
    if missing:
        raise ValidationError(
            _("Missing columns: %(columns)s.") % {"columns": ", ".join(sorted(missing))}
        )
    units = {
        u.code: u
        for u in OrganizationalUnit.objects.filter(
            path__startswith=definition.responsible_unit.path
        )
    }
    rows: list[dict[str, Any]] = []
    all_errors: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for line, raw in enumerate(reader, start=2):
        if line - 1 > MAX_IMPORT_ROWS:
            raise ValidationError(_("The file has too many rows."))
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        errors: list[str] = []
        period = row.get("period", "")
        if not period:
            errors.append(_("The period is empty."))
        unit = units.get(row.get("unit_code") or definition.responsible_unit.code)
        if unit is None:
            errors.append(_("Unknown unit or outside the indicator scope."))
        elif not has_permission(actor, services.ADD_OBSERVATION, unit):
            errors.append(_("You cannot record data for this unit."))
        data: dict[str, Any] = {
            "value": _decimal(row.get("value", ""), "value", errors),
            "numerator": _decimal(row.get("numerator", ""), "numerator", errors),
            "denominator": _decimal(row.get("denominator", ""), "denominator", errors),
            "qualitative_value": row.get("qualitative_value", ""),
            "source": row.get("source", ""),
            "notes": row.get("notes", ""),
        }
        if not data["source"]:
            errors.append(_("The source is empty."))
        try:
            value, _n, _d = services._measurement_values(definition, data)
        except ValidationError as exc:
            errors += [str(m) for msgs in exc.message_dict.values() for m in msgs]
            value = None
        key = (period, unit.pk if unit else 0)
        if key in seen:
            errors.append(_("Duplicate period and unit in the file."))
        seen.add(key)
        existing = (
            IndicatorObservation.objects.filter(
                definition__code=definition.code, period=period, responsible_unit=unit
            ).first()
            if unit and period
            else None
        )
        if existing is not None and mode == "create":
            errors.append(_("An observation already exists for this period and unit."))
        if existing is not None and existing.definition_id != definition.pk and mode == "revise":
            errors.append(_("The existing observation belongs to another definition version."))
        if existing is None and mode == "revise":
            errors.append(_("There is no observation to revise for this period and unit."))
        rows.append(
            {
                "line": line,
                "period": period,
                "unit": unit.pk if unit else None,
                "unit_code": unit.code if unit else row.get("unit_code", ""),
                "observation": existing.pk if existing else None,
                "computed_value": None if value is None else str(value),
                "data": {k: (None if v is None else str(v)) for k, v in data.items()},
                "errors": errors,
            }
        )
        if errors:
            all_errors.append({"line": line, "errors": errors})
    batch = ObservationImport.objects.create(
        definition=definition,
        filename=filename[:255],
        sha256=hashlib.sha256(content).hexdigest(),
        rows=rows,
        errors=all_errors,
        uploaded_by=actor,
    )
    audit.record(
        actor=actor,
        action="indicator.import_preview",
        entity=batch,
        changes={"rows": len(rows), "errors": len(all_errors), "mode": mode},
    )
    return batch


@transaction.atomic
def apply_import(*, import_id: int, actor: User) -> ObservationImport:
    """All rows or none: any failure rolls back the whole import."""
    batch = (
        ObservationImport.objects.select_for_update().select_related("definition").get(pk=import_id)
    )
    if batch.uploaded_by_id != actor.pk and not actor.is_superuser:
        raise ValidationError(_("Only the person who uploaded the file can apply it."))
    if batch.status != ImportStatus.PREVIEW:
        raise ValidationError(_("The import was already applied or discarded."))
    if batch.errors:
        raise ValidationError(_("Fix the errors in the file and upload it again."))
    if not batch.rows:
        raise ValidationError(_("The file has no rows."))
    created_obs: list[int] = []
    created_rev: list[int] = []
    for row in batch.rows:
        data = {
            k: (Decimal(v) if k in ("value", "numerator", "denominator") and v else v)
            for k, v in row["data"].items()
        }
        data = {
            k: ("" if v is None and k in ("qualitative_value", "notes", "source") else v)
            for k, v in data.items()
        }
        if row["observation"] is None:
            obs = services.record_observation(
                definition_id=batch.definition_id,
                period=row["period"],
                responsible_unit_id=row["unit"],
                data=data,
                actor=actor,
            )
            created_obs.append(obs.pk)
        else:
            rev = services.revise_observation(
                observation_id=row["observation"], data=data, actor=actor
            )
            created_rev.append(rev.pk)
    batch.status = ImportStatus.APPLIED
    batch.applied_at = timezone.now()
    batch.created_observations = created_obs
    batch.created_revisions = created_rev
    batch.save()
    audit.record(
        actor=actor,
        action="indicator.import_apply",
        entity=batch,
        changes={"observations": len(created_obs), "revisions": len(created_rev)},
    )
    return batch


@transaction.atomic
def discard_import(*, import_id: int, actor: User) -> ObservationImport:
    batch = ObservationImport.objects.select_for_update().get(pk=import_id)
    if batch.uploaded_by_id != actor.pk and not actor.is_superuser:
        raise ValidationError(_("Only the person who uploaded the file can discard it."))
    if batch.status != ImportStatus.PREVIEW:
        raise ValidationError(_("The import was already applied or discarded."))
    batch.status = ImportStatus.DISCARDED
    batch.save(update_fields=["status"])
    return batch
