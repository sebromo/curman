from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import models

from apps.identity.models import User
from common.request_context import request_id_var

from .models import AuditRecord

_SENSITIVE = {"password", "token", "secret"}


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, datetime | date | Decimal):
        return str(value)
    return str(value)


def snapshot(instance: models.Model) -> dict[str, Any]:
    """Field values of a model instance, safe for JSON and free of credentials."""
    return {
        f.attname: _plain(getattr(instance, f.attname))
        for f in instance._meta.concrete_fields
        if not getattr(f, "auto_now", False) and not any(word in f.name for word in _SENSITIVE)
    }


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[Any]]:
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}


def record(
    *,
    actor: User | None,
    action: str,
    entity: models.Model | None = None,
    entity_type: str = "",
    entity_id: str = "",
    entity_label: str = "",
    changes: dict[str, Any] | None = None,
    context: str = "",
) -> AuditRecord:
    if entity is not None:
        entity_type = f"{entity._meta.app_label}.{entity._meta.model_name}"
        entity_id = str(entity.pk)
        entity_label = str(entity)[:300]
    return AuditRecord.objects.create(
        actor=actor if actor is not None and actor.pk else None,
        actor_username=actor.get_username() if actor is not None and actor.pk else "",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_label=entity_label[:300],
        changes=changes or {},
        context=context[:200],
        request_id=request_id_var.get(),
    )
