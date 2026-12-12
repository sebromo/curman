"""Application services for regulatory governance. Views, admin actions and commands call these.

Every write checks permissions with ``access_control.services.require`` and is audited.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from .models import (
    ApplicabilityRule,
    FrameworkNode,
    FrameworkVersion,
    RegulatoryInstrument,
    VerificationEvent,
    VerificationStatus,
    VersionStatus,
)

PUBLISH_PERMISSION = "regulatory_framework.publish_frameworkversion"
VALIDATE_PERMISSION = "regulatory_framework.validate_content"
CHANGE_VERSION_PERMISSION = "regulatory_framework.change_frameworkversion"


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
    if version.verification_status == VerificationStatus.PENDING_VALIDATION:
        raise ValidationError(_("The content must be validated before publication."))
    if version.effective_from is None:
        raise ValidationError(_("An effective date is required to publish."))
    pending_nodes = version.nodes.filter(
        verification_status=VerificationStatus.PENDING_VALIDATION
    ).count()
    if pending_nodes:
        raise ValidationError(
            _("%(count)s structure elements are still pending validation.")
            % {"count": pending_nodes}
        )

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
    if not notes.strip():
        raise ValidationError(_("A justification is required to change a verification status."))
    model = _TARGETS.get(target)
    if model is None:
        raise ValidationError(_("Unknown target."))
    record = model._default_manager.select_for_update().get(pk=target_id)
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
