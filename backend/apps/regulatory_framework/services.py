"""Application services for regulatory governance. Views, admin actions and commands call these.

Every write checks permissions with ``access_control.services.require`` and is audited.
"""

from datetime import date, timedelta
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User
from common.uploads import store_private, stored_sha256

from . import applicability
from .models import (
    AccessKind,
    ApplicabilityRule,
    FrameworkNode,
    FrameworkVersion,
    InstrumentDocument,
    ProcessType,
    RegulatoryInstrument,
    ResolutionRecord,
    VerificationEvent,
    VerificationStatus,
    VersionStatus,
)
from .selectors import publication_blockers

PUBLISH_PERMISSION = "regulatory_framework.publish_frameworkversion"
VALIDATE_PERMISSION = "regulatory_framework.validate_content"
OFFICIAL_PERMISSION = "regulatory_framework.verify_officially"
CHANGE_VERSION_PERMISSION = "regulatory_framework.change_frameworkversion"
ADD_DOCUMENT_PERMISSION = "regulatory_framework.add_instrumentdocument"
# Official texts are kept as documents; images and spreadsheets are not accepted as sources.
DOCUMENT_EXTENSIONS = (".pdf", ".docx", ".txt")


def _lock_version(version_id: int) -> FrameworkVersion:
    return FrameworkVersion.objects.select_for_update().get(pk=version_id)


@transaction.atomic
def submit_for_review(*, version_id: int, actor: User) -> FrameworkVersion:
    require(actor, CHANGE_VERSION_PERMISSION)
    version = _lock_version(version_id)
    if version.status != VersionStatus.DRAFT:
        raise ValidationError(_("Only draft versions can be submitted for review."))
    version.status = VersionStatus.IN_REVIEW
    version.save()
    audit.record(actor=actor, action="regulatory.submit_for_review", entity=version)
    return version


@transaction.atomic
def return_to_draft(*, version_id: int, actor: User, notes: str) -> FrameworkVersion:
    """Sends a version in review back for corrections (reviewers' notes are audited)."""
    require(actor, CHANGE_VERSION_PERMISSION)
    if not notes.strip():
        raise ValidationError(_("Explain why the version is returned to draft."))
    version = _lock_version(version_id)
    if version.status != VersionStatus.IN_REVIEW:
        raise ValidationError(_("Only versions in review can be returned to draft."))
    version.status = VersionStatus.DRAFT
    version.save()
    audit.record(
        actor=actor,
        action="regulatory.return_to_draft",
        entity=version,
        changes={"notes": notes},
    )
    return version


@transaction.atomic
def publish_version(*, version_id: int, actor: User) -> FrameworkVersion:
    """Publish a reviewed version and, when it replaces another, mark that one superseded."""
    require(actor, PUBLISH_PERMISSION)
    version = _lock_version(version_id)
    if version.status != VersionStatus.IN_REVIEW:
        raise ValidationError(_("Only versions in review can be published."))
    if version.effective_from is None:
        raise ValidationError(_("An effective date is required to publish."))
    problems = publication_blockers(version)
    if problems:
        raise ValidationError(problems)

    previous = version.supersedes
    if previous is not None:
        previous = _lock_version(previous.pk)
        if previous.status != VersionStatus.PUBLISHED:
            raise ValidationError(_("Only a published version can be superseded."))

    version.status = VersionStatus.PUBLISHED
    version.published_at = timezone.now()
    version.published_by = actor
    version.save()
    audit.record(actor=actor, action="regulatory.publish", entity=version)

    if previous is not None:
        previous.status = VersionStatus.SUPERSEDED
        if previous.effective_until is None:
            previous.effective_until = version.effective_from - timedelta(days=1)
        previous.save()
        audit.record(
            actor=actor,
            action="regulatory.supersede",
            entity=previous,
            changes={"superseded_by": version.pk},
        )
    return version


type VerifiableModel = RegulatoryInstrument | FrameworkVersion | FrameworkNode | ApplicabilityRule

_TARGETS: dict[str, type[models.Model]] = {
    "instrument": RegulatoryInstrument,
    "version": FrameworkVersion,
    "node": FrameworkNode,
    "rule": ApplicabilityRule,
}


@transaction.atomic
def set_verification_status(
    *, target: str, target_id: int, to_status: str, notes: str, actor: User
) -> VerificationEvent:
    """Changes the verification status of one record and appends it to its history.

    Validating content is a human decision: it always needs a justification, and the model
    guards still apply (published versions and their structure cannot change).
    """
    require(actor, VALIDATE_PERMISSION)
    if to_status not in VerificationStatus.values:
        raise ValidationError(_("Unknown verification status."))
    if to_status == VerificationStatus.OFFICIALLY_VERIFIED:
        # Confirming legal authenticity and validity is a separate responsibility from
        # validating the institution's reading of a document.
        require(actor, OFFICIAL_PERMISSION)
    if not notes.strip():
        raise ValidationError(_("A justification is required to change a verification status."))
    model = _TARGETS.get(target)
    if model is None:
        raise ValidationError(_("Unknown target."))
    record = model._default_manager.select_for_update().get(pk=target_id)
    if (
        isinstance(record, RegulatoryInstrument)
        and to_status == VerificationStatus.OFFICIALLY_VERIFIED
        and not record.documents.filter(
            verified_at__isnull=False,
            access_kind__in=[AccessKind.OFFICIAL_PUBLISHER, AccessKind.OFFICIAL_COMPILATION],
        ).exists()
    ):
        # A URL or a secondary copy does not establish legal authenticity.
        raise ValidationError(
            _(
                "An instrument can only be officially verified with a verified copy obtained "
                "from the official publisher or an official legal compilation."
            )
        )
    from_status = record.verification_status  # type: ignore[attr-defined]
    if from_status == to_status:
        raise ValidationError(_("The record already has this verification status."))
    record.verification_status = to_status  # type: ignore[attr-defined]
    record.save()
    event = VerificationEvent.objects.create(
        **{target: record},
        from_status=from_status,
        to_status=to_status,
        notes=notes,
        actor=actor,
    )
    audit.record(
        actor=actor,
        action="regulatory.verify",
        entity=record,
        changes={"verification_status": [from_status, to_status], "notes": notes},
    )
    return event


@transaction.atomic
def set_rule_active(*, rule_id: int, is_active: bool, notes: str, actor: User) -> ApplicabilityRule:
    require(actor, "regulatory_framework.change_applicabilityrule")
    if not notes.strip():
        raise ValidationError(_("Explain why the rule is activated or deactivated."))
    rule = ApplicabilityRule.objects.select_for_update().get(pk=rule_id)
    rule.is_active = is_active
    rule.save(update_fields=["is_active", "updated_at"])
    audit.record(
        actor=actor,
        action="regulatory.rule_active",
        entity=rule,
        changes={"is_active": is_active, "notes": notes},
    )
    return rule


RECORD_PERMISSION = "regulatory_framework.add_resolutionrecord"


@transaction.atomic
def record_resolution(
    *,
    process_type_code: str,
    reference_date: date,
    subject_kind: str,
    date_basis: str,
    include_unvalidated: bool,
    actor: User,
    as_of: date | None = None,
    subject_reference: str = "",
    purpose: str = "",
    check_permission: bool = True,
) -> ResolutionRecord:
    """Compute an applicability answer and keep it, with its full basis, permanently.

    ``check_permission=False`` is for other modules' services that already authorized the
    operation (e.g. pinning a framework version when a quality process is created)."""
    if check_permission:
        require(actor, RECORD_PERMISSION)
    process_type = ProcessType.objects.get(code=process_type_code)
    result = applicability.resolve(
        process_type_code=process_type_code,
        reference_date=reference_date,
        subject_kind=subject_kind,
        date_basis=date_basis,
        include_unvalidated=include_unvalidated,
        as_of=as_of,
    )
    record = ResolutionRecord.objects.create(
        process_type=process_type,
        reference_date=reference_date,
        as_of=result.as_of or timezone.localdate(),
        subject_kind=subject_kind,
        date_basis=date_basis,
        include_unvalidated=include_unvalidated,
        min_verification=settings.REGULATORY_MIN_VERIFICATION,
        outcome=result.outcome,
        version=result.version,
        provisional=result.provisional,
        interpretive=result.interpretive,
        subject_reference=subject_reference,
        purpose=purpose,
        snapshot=applicability.snapshot(result),
        recorded_by=actor,
    )
    audit.record(
        actor=actor,
        action="regulatory.record_resolution",
        entity=record,
        changes={"outcome": record.outcome, "version": record.version_id},
    )
    return record


@transaction.atomic
def add_instrument_document(
    *,
    instrument_id: int,
    upload: UploadedFile[Any],
    access_kind: str,
    publisher: str,
    accessed_on: date,
    actor: User,
    source_url: str = "",
    notes: str = "",
) -> InstrumentDocument:
    """Stores a copy of an instrument's text privately, with its SHA-256 checksum."""
    require(actor, ADD_DOCUMENT_PERMISSION)
    if access_kind not in AccessKind.values:
        raise ValidationError({"access_kind": _("Unknown source kind.")})
    if not publisher.strip():
        raise ValidationError({"publisher": _("State who published this copy.")})
    if accessed_on > timezone.localdate():
        raise ValidationError({"accessed_on": _("The access date cannot be in the future.")})
    instrument = RegulatoryInstrument.objects.select_for_update().get(pk=instrument_id)
    stored = store_private(upload, prefix="regulatory-sources", allowed=DOCUMENT_EXTENSIONS)
    if instrument.documents.filter(sha256=stored.sha256).exists():
        raise ValidationError(_("This exact file is already recorded for the instrument."))
    document = InstrumentDocument.objects.create(
        instrument=instrument,
        storage_path=stored.path,
        original_filename=stored.filename,
        content_type=stored.content_type,
        size=stored.size,
        sha256=stored.sha256,
        access_kind=access_kind,
        publisher=publisher.strip(),
        source_url=source_url,
        accessed_on=accessed_on,
        notes=notes,
        uploaded_by=actor,
    )
    audit.record(
        actor=actor,
        action="regulatory.add_source_document",
        entity=document,
        changes={
            "instrument": instrument.pk,
            "sha256": document.sha256,
            "size": document.size,
            "access_kind": access_kind,
        },
    )
    return document


@transaction.atomic
def verify_instrument_document(*, document_id: int, notes: str, actor: User) -> InstrumentDocument:
    """Records that a reviewer checked the instrument's data against this stored copy.

    The stored file is re-hashed first: a copy whose bytes changed cannot be verified."""
    require(actor, VALIDATE_PERMISSION)
    if not notes.strip():
        raise ValidationError(
            _("Describe what was checked: complete wording, dates and legal status.")
        )
    document = InstrumentDocument.objects.select_for_update().get(pk=document_id)
    if document.is_verified:
        raise ValidationError(_("This source document is already verified."))
    if settings.REGULATORY_SEPARATE_SOURCE_VERIFIER and document.uploaded_by_id == actor.pk:
        raise ValidationError(_("The person who uploaded a source document cannot verify it."))
    if stored_sha256(document.storage_path) != document.sha256:
        raise ValidationError(
            _("The stored file no longer matches its recorded checksum; it cannot be verified.")
        )
    document.verified_by = actor
    document.verified_at = timezone.now()
    document.verification_notes = notes
    document.save()
    audit.record(
        actor=actor,
        action="regulatory.verify_source_document",
        entity=document,
        changes={"sha256": document.sha256, "notes": notes},
    )
    return document
