"""Master table formats, filling, checks, approval and export."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from . import imports
from .models import (
    ColumnType,
    DefinitionStatus,
    MasterTableColumn,
    MasterTableDefinition,
    MasterTableRow,
    MasterTableSnapshot,
    SnapshotStatus,
)

PERM_PUBLISH = "master_tables.publish_mastertabledefinition"
PERM_CHANGE_DEF = "master_tables.change_mastertabledefinition"
PERM_FILL = "master_tables.change_mastertablesnapshot"
PERM_ADD_SNAPSHOT = "master_tables.add_mastertablesnapshot"
PERM_APPROVE = "master_tables.approve_mastertablesnapshot"


@transaction.atomic
def publish_definition(*, definition_id: int, actor: User) -> MasterTableDefinition:
    definition = MasterTableDefinition.objects.select_for_update().get(pk=definition_id)
    require(actor, PERM_PUBLISH, definition.responsible_unit)
    if definition.status != DefinitionStatus.DRAFT:
        raise ValidationError(_("Only draft formats can be published."))
    columns = list(definition.columns.all())
    if not columns:
        raise ValidationError(_("Define at least one column."))
    for c in columns:
        if c.data_type == ColumnType.CHOICE and not c.choices:
            raise ValidationError(_("%(col)s needs its list of choices.") % {"col": c.label})
    MasterTableDefinition.objects.filter(
        code=definition.code, status=DefinitionStatus.PUBLISHED
    ).exclude(pk=definition.pk).update(status=DefinitionStatus.RETIRED)
    definition.status = DefinitionStatus.PUBLISHED
    definition.published_at = timezone.now()
    definition.save()
    audit.record(actor=actor, action="master_tables.publish", entity=definition)
    return definition


@transaction.atomic
def new_version(*, definition_id: int, actor: User) -> MasterTableDefinition:
    source = MasterTableDefinition.objects.select_for_update().get(pk=definition_id)
    require(actor, PERM_CHANGE_DEF, source.responsible_unit)
    if MasterTableDefinition.objects.filter(
        code=source.code, status=DefinitionStatus.DRAFT
    ).exists():
        raise ValidationError(_("A draft version already exists."))
    latest = MasterTableDefinition.objects.filter(code=source.code).order_by("-version").first()
    copy = MasterTableDefinition.objects.create(
        code=source.code,
        version=(latest.version if latest else source.version) + 1,
        name=source.name,
        purpose=source.purpose,
        source_reference=source.source_reference,
        data_sources=source.data_sources,
        requires_approval=source.requires_approval,
        responsible_unit=source.responsible_unit,
        created_by=actor,
    )
    for c in source.columns.all():
        MasterTableColumn.objects.create(
            definition=copy,
            code=c.code,
            label=c.label,
            help_text=c.help_text,
            data_type=c.data_type,
            required=c.required,
            is_key=c.is_key,
            choices=c.choices,
            min_value=c.min_value,
            max_value=c.max_value,
            position=c.position,
        )
    audit.record(actor=actor, action="master_tables.new_version", entity=copy)
    return copy


def _clean_value(column: MasterTableColumn, raw: Any) -> tuple[Any, str | None]:
    if raw in (None, ""):
        return None, (_("Required.") if column.required else None)
    t = column.data_type
    try:
        if t == ColumnType.INTEGER:
            value: Any = int(str(raw))
            number = Decimal(value)
        elif t == ColumnType.DECIMAL:
            number = Decimal(str(raw).strip().replace(",", "."))
            # NaN and Infinity are not amounts; 1e3 is stored as 1000 so views can read it.
            if not number.is_finite():
                raise ValueError(raw)
            value = format(number, "f")
        elif t == ColumnType.DATE:
            try:
                parsed = raw if isinstance(raw, date) else parse_date(str(raw))
            except ValueError:  # well formed but impossible, like 2026-02-30
                parsed = None
            if parsed is None:
                return None, _("Not a valid date (YYYY-MM-DD).")
            return parsed.isoformat(), None
        elif t == ColumnType.BOOLEAN:
            if str(raw).lower() in ("true", "1", "si", "sí", "yes"):
                return True, None
            if str(raw).lower() in ("false", "0", "no"):
                return False, None
            return None, _("Use yes or no.")
        elif t == ColumnType.CHOICE:
            if str(raw) not in [str(c) for c in column.choices]:
                return None, _("Not one of the allowed values.")
            return str(raw), None
        else:
            return str(raw).strip(), None
    except ValueError, InvalidOperation:
        return None, _("Not a valid number.")
    if column.min_value is not None and number < column.min_value:
        return None, _("Below the minimum allowed.")
    if column.max_value is not None and number > column.max_value:
        return None, _("Above the maximum allowed.")
    return value, None


def check_rows(
    columns: list[MasterTableColumn], rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Clean values and report problems per row and column, including duplicate keys."""
    cleaned: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    keys = [c for c in columns if c.is_key]
    seen: dict[tuple[Any, ...], int] = {}
    for index, raw in enumerate(rows):
        values: dict[str, Any] = {}
        errors: dict[str, str] = {}
        for column in columns:
            value, error = _clean_value(column, raw.get(column.code))
            values[column.code] = value
            if error:
                errors[column.code] = error
        unknown = set(raw) - {c.code for c in columns}
        if unknown:
            errors["_"] = _("Unknown columns: %(cols)s.") % {"cols": ", ".join(sorted(unknown))}
        if keys:
            key = tuple(values.get(k.code) for k in keys)
            if key in seen:
                errors["_key"] = _("Duplicates row %(row)s.") % {"row": seen[key] + 1}
            else:
                seen[key] = index
        cleaned.append(values)
        if errors:
            problems.append({"row": index + 1, "messages": errors})
    return cleaned, problems


@transaction.atomic
def create_snapshot(*, data: dict[str, Any], actor: User) -> MasterTableSnapshot:
    definition: MasterTableDefinition = data["definition"]
    require(actor, PERM_ADD_SNAPSHOT, data["unit"])
    if definition.status != DefinitionStatus.PUBLISHED:
        raise ValidationError(_("Use a published format."))
    if not data["unit"].path.startswith(definition.responsible_unit.path):
        raise ValidationError({"unit": _("The unit is outside the format's scope.")})
    process = data.get("process")
    if process is not None and process.is_archived:
        raise ValidationError({"process": _("The process is archived; its record is read-only.")})
    snapshot = MasterTableSnapshot(created_by=actor, **data)
    snapshot.full_clean()
    snapshot.save()
    audit.record(actor=actor, action="create", entity=snapshot, changes=audit.snapshot(snapshot))
    return snapshot


@transaction.atomic
def replace_rows(*, snapshot_id: int, rows: list[dict[str, Any]], actor: User) -> dict[str, Any]:
    """Store the rows of a draft table. Rows with problems are stored as entered so work is
    not lost; submission requires a clean table."""
    snapshot = (
        MasterTableSnapshot.objects.select_for_update().select_related("unit").get(pk=snapshot_id)
    )
    require(actor, PERM_FILL, snapshot.unit)
    if snapshot.status != SnapshotStatus.DRAFT:
        raise ValidationError(_("Only draft tables can change."))
    columns = list(snapshot.definition.columns.all())
    cleaned, problems = check_rows(columns, rows)
    snapshot.rows.all().delete()
    MasterTableRow.objects.bulk_create(
        MasterTableRow(
            snapshot=snapshot,
            position=i,
            values={
                c.code: (
                    cleaned[i][c.code] if cleaned[i][c.code] is not None else rows[i].get(c.code)
                )
                for c in columns
            },
        )
        for i in range(len(rows))
    )
    audit.record(
        actor=actor,
        action="master_tables.rows",
        entity=snapshot,
        changes={"rows": len(rows), "problems": len(problems)},
    )
    return {"rows": len(rows), "problems": problems}


def quality(snapshot: MasterTableSnapshot) -> dict[str, Any]:
    columns = list(snapshot.definition.columns.all())
    rows = [r.values for r in snapshot.rows.all()]
    _cleaned, problems = check_rows(columns, rows)
    total_cells = len(rows) * len(columns)
    filled = sum(1 for r in rows for c in columns if r.get(c.code) not in (None, ""))
    return {
        "rows": len(rows),
        "completeness": round(100 * filled / total_cells, 1) if total_cells else None,
        "problems": problems,
    }


@transaction.atomic
def submit(*, snapshot_id: int, actor: User) -> MasterTableSnapshot:
    """Sends a complete table for review or, if its format needs no approval, finalizes it."""
    snapshot = (
        MasterTableSnapshot.objects.select_for_update()
        .select_related("unit", "definition")
        .get(pk=snapshot_id)
    )
    require(actor, PERM_FILL, snapshot.unit)
    if snapshot.status != SnapshotStatus.DRAFT:
        raise ValidationError(_("Only drafts can be submitted."))
    report = quality(snapshot)
    if not report["rows"]:
        raise ValidationError(_("The table has no rows."))
    if report["problems"]:
        raise ValidationError(
            _("%(count)s rows have problems; fix them first.") % {"count": len(report["problems"])}
        )
    snapshot.submitted_by = actor
    if snapshot.definition.requires_approval:
        snapshot.status = SnapshotStatus.SUBMITTED
        action = "master_tables.submit"
    else:
        # The format needs no second person: a complete table is final once submitted.
        snapshot.status = SnapshotStatus.APPROVED
        snapshot.approved_by = actor
        snapshot.approved_at = timezone.now()
        action = "master_tables.finalize"
    snapshot.save()
    audit.record(actor=actor, action=action, entity=snapshot)
    return snapshot


@transaction.atomic
def review(*, snapshot_id: int, approve: bool, actor: User, notes: str = "") -> MasterTableSnapshot:
    snapshot = (
        MasterTableSnapshot.objects.select_for_update().select_related("unit").get(pk=snapshot_id)
    )
    require(actor, PERM_APPROVE, snapshot.unit)
    if snapshot.status != SnapshotStatus.SUBMITTED:
        raise ValidationError(_("Only submitted tables can be reviewed."))
    if snapshot.submitted_by_id == actor.pk and not actor.is_superuser:
        raise ValidationError(_("The table cannot be approved by whoever submitted it."))
    if not approve and not notes.strip():
        raise ValidationError({"notes": _("Explain what must change.")})
    snapshot.review_notes = notes.strip()
    if approve:
        snapshot.status = SnapshotStatus.APPROVED
        snapshot.approved_by = actor
        snapshot.approved_at = timezone.now()
    else:
        snapshot.status = SnapshotStatus.DRAFT
    snapshot.save()
    audit.record(
        actor=actor,
        action="master_tables.approve" if approve else "master_tables.return",
        entity=snapshot,
        context=notes[:200],
    )
    return snapshot


PREVIEW_ROWS = 20
PREVIEW_PROBLEMS = 100


def _import_target(snapshot_id: int, actor: User, *, lock: bool) -> MasterTableSnapshot:
    snapshots = MasterTableSnapshot.objects.select_related("unit", "definition")
    snapshot = (snapshots.select_for_update() if lock else snapshots).get(pk=snapshot_id)
    require(actor, PERM_FILL, snapshot.unit)
    if snapshot.status != SnapshotStatus.DRAFT:
        raise ValidationError(_("Only draft tables can change."))
    return snapshot


def preview_import(
    *,
    snapshot_id: int,
    filename: str,
    content: bytes,
    actor: User,
    mapping: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read a file and show how it would fill the table, without writing anything."""
    snapshot = _import_target(snapshot_id, actor, lock=False)
    columns = list(snapshot.definition.columns.all())
    source = imports.read_file(filename, content)
    chosen = imports.clean_mapping(columns, source.headers, mapping)
    cleaned, problems = check_rows(columns, imports.map_rows(source, chosen))
    used = {h for h in chosen.values() if h}
    return {
        "format": source.format,
        "headers": source.headers,
        "mapping": chosen,
        "unmapped_headers": [h for h in source.headers if h not in used],
        "total_rows": len(cleaned),
        "sample": cleaned[:PREVIEW_ROWS],
        "problem_count": len(problems),
        "problems": problems[:PREVIEW_PROBLEMS],
    }


@transaction.atomic
def apply_import(
    *,
    snapshot_id: int,
    filename: str,
    content: bytes,
    actor: User,
    mapping: dict[str, Any] | None = None,
    mode: str = "replace",
) -> dict[str, Any]:
    """Fill the table from a file: `replace` its rows or `append` to them. As with typed rows,
    rows with problems are kept as entered so they can be fixed before submission."""
    snapshot = _import_target(snapshot_id, actor, lock=True)
    columns = list(snapshot.definition.columns.all())
    source = imports.read_file(filename, content)
    chosen = imports.clean_mapping(columns, source.headers, mapping)
    if not any(chosen.values()):
        raise ValidationError({"mapping": _("Map at least one column of the file.")})
    incoming = imports.map_rows(source, chosen)
    existing = [dict(r.values) for r in snapshot.rows.all()] if mode == "append" else []
    if len(existing) + len(incoming) > imports.MAX_IMPORT_ROWS:
        raise ValidationError(
            _("The table would have more than %(max)s rows.") % {"max": imports.MAX_IMPORT_ROWS}
        )
    replace_rows(snapshot_id=snapshot.pk, rows=existing + incoming, actor=actor)
    audit.record(
        actor=actor,
        action="master_tables.import",
        entity=snapshot,
        changes={"format": source.format, "mode": mode, "rows": len(incoming)},
    )
    return quality(MasterTableSnapshot.objects.get(pk=snapshot.pk))
