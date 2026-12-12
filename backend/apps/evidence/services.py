from __future__ import annotations

import hashlib
import os
import re
import uuid
from typing import Any

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    EvidenceItem,
    EvidenceLink,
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
    if magic is None:
        try:
            head.decode("utf-8")
        except UnicodeDecodeError:
            try:
                head[:-3].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValidationError(_("The file content does not match its extension.")) from exc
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
def verify_version(*, version_id: int, approve: bool, actor: User) -> EvidenceVersion:
    version = (
        EvidenceVersion.objects.select_for_update()
        .select_related("item__responsible_unit")
        .get(pk=version_id)
    )
    require(actor, "evidence.verify_evidenceversion", version.item.responsible_unit)
    version.verification_status = (
        VerificationStatus.VERIFIED if approve else VerificationStatus.REJECTED
    )
    version.verified_by = actor
    version.verified_at = timezone.now()
    version.save(update_fields=["verification_status", "verified_by", "verified_at"])
    audit.record(
        actor=actor,
        action="evidence.verify",
        entity=version,
        changes={"status": version.verification_status},
    )
    return version


def resolve_target(target_type: str, target_id: int) -> tuple[ContentType, Any]:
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
    *, version_id: int, target_type: str, target_id: int, purpose: str, actor: User
) -> EvidenceLink:
    """Links an exact version to a record; the actor needs `change` permission on the target."""
    version = EvidenceVersion.objects.select_related("item__responsible_unit").get(pk=version_id)
    if not can_access_version(actor, version):
        raise PermissionDenied
    content_type, target = resolve_target(target_type, target_id)
    require(actor, f"{content_type.app_label}.change_{content_type.model}")
    link, created = EvidenceLink.objects.get_or_create(
        version=version,
        target_type=content_type,
        target_id=target.pk,
        defaults={"purpose": purpose, "linked_by": actor},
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
