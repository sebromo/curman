"""Retention of archived processes.

The institution sets how long it keeps the record of each kind of process (RetentionRule), with
no defaults. CurMan counts the period from the archive date and shows when it is reached; it
never deletes anything, because disposal belongs to the institution's records-management
system."""

import datetime
from typing import Any

from django.db import transaction
from django.db.models import OuterRef, QuerySet, Subquery
from django.utils import timezone

from apps.access_control.services import require_institution_scope
from apps.audit import services as audit
from apps.identity.models import User

from .models import ProcessStatus, QualityProcess, RetentionRule, StatusChange

PERM_CHANGE_RULE = "quality_processes.change_retentionrule"


def with_archived_at(qs: QuerySet[QualityProcess]) -> QuerySet[QualityProcess]:
    """Annotates `archived_at`: when the process entered the archived status (from its history)."""
    moved = StatusChange.objects.filter(
        process=OuterRef("pk"), to_status=ProcessStatus.ARCHIVED
    ).order_by("-occurred_at")
    return qs.annotate(archived_at=Subquery(moved.values("occurred_at")[:1]))


def rules_by_kind() -> dict[str, RetentionRule]:
    return {rule.kind: rule for rule in RetentionRule.objects.all()}


def _add_years(day: datetime.date, years: int) -> datetime.date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February
        return day.replace(year=day.year + years, day=28)


def retention_until(
    kind: str, archived_at: datetime.datetime | None, rules: dict[str, RetentionRule]
) -> datetime.date | None:
    """The day the retention period ends, or None without an archive date or a rule."""
    rule = rules.get(kind)
    if archived_at is None or rule is None:
        return None
    return _add_years(timezone.localdate(archived_at), rule.retention_years)


def retention(
    process: QualityProcess, rules: dict[str, RetentionRule] | None = None
) -> dict[str, Any]:
    archived_at = getattr(process, "archived_at", None)
    if archived_at is None and process.status == ProcessStatus.ARCHIVED:
        archived_at = (
            StatusChange.objects.filter(process=process, to_status=ProcessStatus.ARCHIVED)
            .order_by("-occurred_at")
            .values_list("occurred_at", flat=True)
            .first()
        )
    rules = rules_by_kind() if rules is None else rules
    until = retention_until(process.kind, archived_at, rules)
    rule = rules.get(process.kind)
    return {
        "archived_at": archived_at,
        "retention_years": rule.retention_years if rule else None,
        "retention_until": until,
        "retention_reached": until is not None and until <= timezone.localdate(),
        "basis": rule.basis if rule else "",
        "disposition": rule.disposition if rule else "",
    }


@transaction.atomic
def save_rule(*, data: dict[str, Any], actor: User, rule_id: int | None = None) -> RetentionRule:
    """Retention periods are institutional policy: only institution-wide roles set them."""
    require_institution_scope(actor, PERM_CHANGE_RULE)
    if rule_id is None:
        rule = RetentionRule(updated_by=actor)
        before: dict[str, Any] = {}
    else:
        rule = RetentionRule.objects.select_for_update().get(pk=rule_id)
        before = audit.snapshot(rule)
    for field in ("kind", "retention_years", "basis", "disposition"):
        if field in data:
            setattr(rule, field, data[field])
    rule.updated_by = actor
    rule.full_clean()
    rule.save()
    audit.record(
        actor=actor,
        action="create" if rule_id is None else "update",
        entity=rule,
        changes=audit.diff(before, audit.snapshot(rule)),
    )
    return rule


@transaction.atomic
def delete_rule(*, rule_id: int, actor: User) -> None:
    require_institution_scope(actor, "quality_processes.delete_retentionrule")
    rule = RetentionRule.objects.select_for_update().get(pk=rule_id)
    audit.record(actor=actor, action="delete", entity=rule, changes=audit.snapshot(rule))
    rule.delete()
