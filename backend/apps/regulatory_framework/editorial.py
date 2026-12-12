"""Editing regulatory content through the application (besides dataset imports).

Rules that keep history trustworthy:

- Every edit needs the model's add/change permission and is audited.
- Editing content that was already validated sends it back to *pending validation* and appends a
  ``VerificationEvent``: a changed text is not the text someone validated.
- The model guards still apply: published versions and their structure are immutable, and a
  validated applicability rule cannot change (create a new rule and deactivate the old one).
- Verification status, publication status and publication data are never set here; they change
  only through the review/validation/publication services.
"""

from typing import Any

from django.db import models, transaction
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    ApplicabilityRule,
    FrameworkNode,
    FrameworkVersion,
    ProcessType,
    RegulatoryFramework,
    RegulatoryInstrument,
    VerificationEvent,
    VerificationStatus,
)

PROTECTED_FIELDS = frozenset(
    {"verification_status", "status", "published_at", "published_by", "id", "pk"}
)
_EVENT_TARGET: dict[type[models.Model], str] = {
    RegulatoryInstrument: "instrument",
    FrameworkVersion: "version",
    FrameworkNode: "node",
    ApplicabilityRule: "rule",
}
EDITABLE_MODELS = (
    RegulatoryInstrument,
    RegulatoryFramework,
    FrameworkVersion,
    FrameworkNode,
    ApplicabilityRule,
    ProcessType,
)


@transaction.atomic
def save_content(
    *, model: type[models.Model], instance: models.Model | None, data: dict[str, Any], actor: User
) -> models.Model:
    if model not in EDITABLE_MODELS:
        raise ValueError(model)
    meta = model._meta
    require(actor, f"{meta.app_label}.{'add' if instance is None else 'change'}_{meta.model_name}")
    m2m = {k: data[k] for k in list(data) if isinstance(meta.get_field(k), models.ManyToManyField)}
    plain = {k: v for k, v in data.items() if k not in m2m and k not in PROTECTED_FIELDS}

    if instance is None:
        obj = model(**plain)
        obj.full_clean()
        obj.save()
        for name, values in m2m.items():
            getattr(obj, name).set(values)
        audit.record(actor=actor, action="create", entity=obj, changes=audit.snapshot(obj))
        return obj

    obj = model._default_manager.select_for_update().get(pk=instance.pk)
    before = audit.snapshot(obj)
    for name, value in plain.items():
        setattr(obj, name, value)
    changed = audit.diff(before, audit.snapshot(obj))
    m2m_changed = {
        name: values
        for name, values in m2m.items()
        if set(getattr(obj, name).values_list("pk", flat=True)) != {v.pk for v in values}
    }
    if not changed and not m2m_changed:
        return obj
    previous_status: str = getattr(obj, "verification_status", "")
    reset = previous_status not in ("", VerificationStatus.PENDING_VALIDATION) and not (
        isinstance(obj, ApplicabilityRule) and set(changed) <= {"is_active", "notes", "notes_en"}
    )
    if reset:
        setattr(obj, "verification_status", VerificationStatus.PENDING_VALIDATION)  # noqa: B010
    obj.full_clean()
    obj.save()
    for name, values in m2m_changed.items():
        getattr(obj, name).set(values)
    if reset:
        VerificationEvent.objects.create(
            **{_EVENT_TARGET[model]: obj},
            from_status=previous_status,
            to_status=VerificationStatus.PENDING_VALIDATION,
            notes=_("Content edited; it must be validated again."),
            actor=actor,
        )
    audit.record(
        actor=actor,
        action="update",
        entity=obj,
        changes={**changed, **dict.fromkeys(m2m_changed, "changed")},
    )
    return obj
