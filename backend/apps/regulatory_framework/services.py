"""Application services for regulatory governance. Views and admin actions call these."""

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.identity.models import User

from .models import FrameworkVersion, VerificationStatus, VersionStatus

PUBLISH_PERMISSION = "regulatory_framework.publish_frameworkversion"


def _lock_version(version_id: int) -> FrameworkVersion:
    return FrameworkVersion.objects.select_for_update().get(pk=version_id)


@transaction.atomic
def submit_for_review(*, version_id: int, actor: User) -> FrameworkVersion:
    version = _lock_version(version_id)
    if not actor.has_perm("regulatory_framework.change_frameworkversion"):
        raise PermissionDenied
    if version.status != VersionStatus.DRAFT:
        raise ValidationError(_("Only draft versions can be submitted for review."))
    version.status = VersionStatus.IN_REVIEW
    version.save()
    return version


@transaction.atomic
def publish_version(*, version_id: int, actor: User) -> FrameworkVersion:
    """Publish a reviewed version and, when it replaces another, mark that one superseded."""
    if not actor.has_perm(PUBLISH_PERMISSION):
        raise PermissionDenied
    version = _lock_version(version_id)
    if version.status != VersionStatus.IN_REVIEW:
        raise ValidationError(_("Only versions in review can be published."))
    if version.verification_status == VerificationStatus.PENDING_VALIDATION:
        raise ValidationError(_("The content must be validated before publication."))
    if version.effective_from is None:
        raise ValidationError(_("An effective date is required to publish."))

    previous = version.supersedes
    if previous is not None:
        previous = _lock_version(previous.pk)
        if previous.status != VersionStatus.PUBLISHED:
            raise ValidationError(_("Only a published version can be superseded."))

    version.status = VersionStatus.PUBLISHED
    version.published_at = timezone.now()
    version.published_by = actor
    version.save()

    if previous is not None:
        previous.status = VersionStatus.SUPERSEDED
        if previous.effective_until is None:
            previous.effective_until = version.effective_from - timedelta(days=1)
        previous.save()
    return version
