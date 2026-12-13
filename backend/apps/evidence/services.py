from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import timedelta
from typing import Any

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require, require_institution_scope
from apps.audit import services as audit
from apps.identity.models import User

from . import content_checks
from .models import (
    EvidenceItem,
    EvidenceLink,
    EvidenceReview,
    EvidenceVersion,
    VerificationStatus,
    private_storage,
)

_ZIP = b"PK\x03\x04"
# extension -> (magic bytes or None for text, content type). Browser-supplied types are ignored.
ALLOWED_TYPES: dict[str, tuple[bytes | None, str]] = {
    ".pdf": (b"%PDF", "application/pdf"),
    ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
    ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    ".docx": (_ZIP, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xlsx": (_ZIP, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".txt": (None, "text/plain"),
    ".csv": (None, "text/csv"),
}


def safe_filename(name: str) -> str:
    base = os.path.basename(name.replace("\\", "/"))
    return re.sub(r"[^\w.\- ]", "_", base)[:200] or "file"


def validate_upload(upload: UploadedFile[Any]) -> tuple[str, str]:
    """Returns (safe filename, detected content type) or raises ValidationError."""
    filename = safe_filename(upload.name or "")
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_TYPES:
        raise ValidationError(_("This file type is not allowed."))
    if upload.size is None or upload.size == 0 or upload.size > settings.EVIDENCE_MAX_BYTES:
        raise ValidationError(_("The file is empty or exceeds the size limit."))
    magic, content_type = ALLOWED_TYPES[extension]
    upload.seek(0)
    head = upload.read(8192)
    upload.seek(0)
    if magic is not None and not head.startswith(magic):
        raise ValidationError(_("The file content does not match its extension."))
    content_checks.inspect(upload, extension, head)
    return filename, content_type


def _can_see_confidential(user: User) -> bool:
    return has_permission(user, "evidence.view_confidential_evidenceitem")


def visible_items(user: User) -> Any:
    qs = EvidenceItem.objects.all()
    return qs if _can_see_confidential(user) else qs.exclude(confidentiality="confidential")


def can_access_version(
    user: User, version: EvidenceVersion, perm: str = "evidence.view_evidenceitem"
) -> bool:
    item = version.item
    if item.confidentiality == "confidential" and not _can_see_confidential(user):
        return False
    return has_permission(user, perm, item.responsible_unit)


@transaction.atomic
def add_version(
    *, item_id: int, upload: UploadedFile[Any], notes: str, actor: User
) -> EvidenceVersion:
    item = (
        EvidenceItem.objects.select_for_update().select_related("responsible_unit").get(pk=item_id)
    )
    require(actor, "evidence.add_evidenceversion", item.responsible_unit)
    filename, content_type = validate_upload(upload)
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    token = uuid.uuid4().hex
    path = private_storage().save(f"evidence/{token[:2]}/{token}", upload)
    number = (item.versions.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    version = EvidenceVersion.objects.create(
        item=item,
        number=number,
        storage_path=path,
        original_filename=filename,
        content_type=content_type,
        size=upload.size or 0,
        sha256=digest.hexdigest(),
        notes=notes,
        uploaded_by=actor,
    )
    audit.record(
        actor=actor,
        action="evidence.upload",
        entity=version,
        changes={"sha256": version.sha256, "size": version.size},
    )
    return version


@transaction.atomic
def verify_version(
    *, version_id: int, approve: bool, actor: User, notes: str = ""
) -> EvidenceVersion:
    """Approve or reject a version. Rejections, and changing an earlier decision, need notes.
    Every decision is appended to the review history."""
    version = (
        EvidenceVersion.objects.select_for_update()
        .select_related("item__responsible_unit")
        .get(pk=version_id)
    )
    require(actor, "evidence.verify_evidenceversion", version.item.responsible_unit)
    decision = VerificationStatus.VERIFIED if approve else VerificationStatus.REJECTED
    changing = version.verification_status != VerificationStatus.UNVERIFIED
    if (not approve or changing) and not notes.strip():
        raise ValidationError(
            {"notes": _("Explain the decision (required to reject or to change a decision).")}
        )
    if (
        settings.EVIDENCE_SEPARATE_VERIFIER
        and version.uploaded_by_id == actor.pk
        and not actor.is_superuser
    ):
        raise ValidationError(_("Evidence cannot be verified by the person who uploaded it."))
    version.verification_status = decision
    version.verified_by = actor
    version.verified_at = timezone.now()
    version.review_notes = notes.strip()
    version.save(
        update_fields=["verification_status", "verified_by", "verified_at", "review_notes"]
    )
    EvidenceReview.objects.create(
        version=version, decision=decision, notes=notes.strip(), actor=actor
    )
    audit.record(
        actor=actor,
        action="evidence.verify",
        entity=version,
        changes={"status": version.verification_status, "notes": notes.strip()},
    )
    return version


def resolve_target(target_type: str, target_id: int) -> tuple[ContentType, Any]:
    if target_type not in settings.EVIDENCE_LINK_TARGETS:
        raise ValidationError(_("Evidence cannot be linked to this type of record."))
    try:
        model = django_apps.get_model(target_type)
    except (LookupError, ValueError) as exc:
        raise ValidationError(_("Unknown target type.")) from exc
    target = model.objects.filter(pk=target_id).first()
    if target is None:
        raise ValidationError(_("The target record does not exist."))
    return ContentType.objects.get_for_model(model), target


@transaction.atomic
def link_evidence(
    *,
    version_id: int,
    target_type: str,
    target_id: int,
    purpose: str,
    actor: User,
    reuse_justification: str = "",
) -> EvidenceLink:
    """Links an exact version to a record; the actor needs `change` permission on the target.

    Evidence is never silently treated as current: rejected versions and inactive items cannot
    be linked, and an item outside its validity period needs a written justification."""
    version = EvidenceVersion.objects.select_related("item__responsible_unit").get(pk=version_id)
    if not can_access_version(actor, version):
        raise PermissionDenied
    item = version.item
    if version.verification_status == VerificationStatus.REJECTED:
        raise ValidationError(_("A rejected version cannot be used as evidence."))
    if not item.is_active:
        raise ValidationError(_("The evidence item is archived."))
    today = timezone.localdate()
    expired = item.valid_until is not None and item.valid_until < today
    if expired and not reuse_justification.strip():
        raise ValidationError(
            {
                "reuse_justification": _(
                    "The evidence is outside its validity period; explain why it still applies."
                )
            }
        )
    content_type, target = resolve_target(target_type, target_id)
    perm = f"{content_type.app_label}.change_{content_type.model}"
    path = settings.EVIDENCE_LINK_TARGETS[target_type]
    if path is None:
        require_institution_scope(actor, perm)
    else:
        unit = target
        if path != "self":
            for part in path.split("__"):
                unit = getattr(unit, part)
        require(actor, perm, unit)
    link, created = EvidenceLink.objects.get_or_create(
        version=version,
        target_type=content_type,
        target_id=target.pk,
        defaults={
            "purpose": purpose,
            "linked_by": actor,
            "reuse_justification": reuse_justification.strip(),
        },
    )
    if created:
        audit.record(
            actor=actor,
            action="evidence.link",
            entity=link,
            changes={"version": version.pk, "target": f"{target_type}:{target_id}"},
        )
    return link


def links_for_target(target: Any) -> Any:
    ct = ContentType.objects.get_for_model(type(target))
    return EvidenceLink.objects.filter(target_type=ct, target_id=target.pk)


def usages(item: EvidenceItem) -> list[dict[str, Any]]:
    """Where each version of an item is used (reuse across processes, plans, scores…)."""
    links = (
        EvidenceLink.objects.filter(version__item=item)
        .select_related("version", "target_type", "linked_by")
        .order_by("-linked_at")
    )
    return [
        {
            "link_id": link.pk,
            "version": link.version.number,
            "target_type": f"{link.target_type.app_label}.{link.target_type.model}",
            "target_id": link.target_id,
            "target_label": str(link.target_label())[:300],
            "purpose": link.purpose,
            "linked_by": link.linked_by.get_username(),
            "linked_at": link.linked_at.isoformat(),
        }
        for link in links
    ]


def expiring_items(days: int) -> Any:
    """Active items whose validity ends within ``days`` (or has ended)."""
    limit = timezone.localdate() + timedelta(days=days)
    return EvidenceItem.objects.filter(
        is_active=True, valid_until__isnull=False, valid_until__lte=limit
    )
