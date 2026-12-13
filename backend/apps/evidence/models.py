from typing import Any

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils.translation import gettext_lazy as _


def private_storage() -> FileSystemStorage:
    """Private storage outside any served directory; files are only reachable through the API."""
    return FileSystemStorage(location=settings.PRIVATE_STORAGE_ROOT, base_url=None)


class Confidentiality(models.TextChoices):
    INTERNAL = "internal", _("Internal")
    RESTRICTED = "restricted", _("Restricted")
    CONFIDENTIAL = "confidential", _("Confidential")


class VerificationStatus(models.TextChoices):
    UNVERIFIED = "unverified", _("Unverified")
    VERIFIED = "verified", _("Verified")
    REJECTED = "rejected", _("Rejected")


class EvidenceCategory(models.Model):
    """Institution-defined classification of evidence (configuration, not code)."""

    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "evidence categories"

    def __str__(self) -> str:
        return self.name


class EvidenceItem(models.Model):
    name = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    document_type = models.CharField(max_length=80, blank=True)
    category = models.ForeignKey(
        EvidenceCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="items"
    )
    source = models.CharField(max_length=200, blank=True)
    period = models.CharField(max_length=40, blank=True)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    responsible_person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    confidentiality = models.CharField(
        max_length=20, choices=Confidentiality.choices, default=Confidentiality.INTERNAL
    )
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("view_confidential_evidenceitem", "Can view confidential evidence")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_until__isnull=True)
                | models.Q(valid_from__isnull=True)
                | models.Q(valid_until__gte=models.F("valid_from")),
                name="evidence_item_valid_period",
            )
        ]

    def __str__(self) -> str:
        return self.name


class EvidenceVersion(models.Model):
    """Immutable uploaded file revision. A new upload never replaces an earlier version."""

    item = models.ForeignKey(EvidenceItem, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    storage_path = models.CharField(max_length=200, editable=False)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    verification_status = models.CharField(
        max_length=20, choices=VerificationStatus.choices, default=VerificationStatus.UNVERIFIED
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    verified_at = models.DateTimeField(null=True)
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["item", "-number"]
        permissions = [("verify_evidenceversion", "Can verify evidence versions")]
        constraints = [
            models.UniqueConstraint(
                fields=["item", "number"], name="evidence_version_unique_number"
            )
        ]

    def __str__(self) -> str:
        return f"{self.item.name} v{self.number}"


class EvidenceLink(models.Model):
    """Pins an exact evidence version to any record (a score, an improvement action...)."""

    version = models.ForeignKey(EvidenceVersion, on_delete=models.PROTECT, related_name="links")
    target_type = models.ForeignKey(ContentType, on_delete=models.PROTECT, related_name="+")
    target_id = models.PositiveBigIntegerField()
    target = GenericForeignKey("target_type", "target_id")
    purpose = models.CharField(max_length=300, blank=True)
    reuse_justification = models.TextField(
        blank=True,
        help_text=_(
            "Why evidence outside its validity period, or already used elsewhere, still applies."
        ),
    )
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    linked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-linked_at"]
        indexes = [models.Index(fields=["target_type", "target_id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "target_type", "target_id"], name="evidence_link_unique"
            )
        ]

    def __str__(self) -> str:
        return f"{self.version} -> {self.target_type_id}:{self.target_id}"

    def target_label(self) -> Any:
        return str(self.target) if self.target is not None else ""


class EvidenceReview(models.Model):
    """Append-only history of verification decisions on a version."""

    version = models.ForeignKey(EvidenceVersion, on_delete=models.PROTECT, related_name="reviews")
    decision = models.CharField(max_length=20, choices=VerificationStatus.choices)
    notes = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        default_permissions = ("view",)

    def __str__(self) -> str:
        return f"{self.version} {self.decision}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("History records cannot be deleted."))


class RequestStatus(models.TextChoices):
    OPEN = "open", _("Requested")
    SUBMITTED = "submitted", _("Submitted for review")
    CORRECTION_REQUESTED = "correction_requested", _("Correction requested")
    ACCEPTED = "accepted", _("Accepted")
    REJECTED = "rejected", _("Rejected")
    CANCELLED = "cancelled", _("Cancelled")


class RequestPriority(models.TextChoices):
    LOW = "low", _("Low")
    MEDIUM = "medium", _("Medium")
    HIGH = "high", _("High")


OPEN_REQUEST_STATUSES = (
    RequestStatus.OPEN,
    RequestStatus.SUBMITTED,
    RequestStatus.CORRECTION_REQUESTED,
)


class EvidenceRequest(models.Model):
    """A request to a person or unit to provide evidence, optionally about a specific record
    (a process requirement, a finding, an improvement action…). Responses are exact evidence
    versions; corrections produce new versions and every step is kept in the history."""

    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    justification = models.TextField(blank=True)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    requested_from = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    target_type = models.ForeignKey(
        ContentType, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    target_id = models.PositiveBigIntegerField(null=True, blank=True)
    target = GenericForeignKey("target_type", "target_id")
    category = models.ForeignKey(
        EvidenceCategory, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    due_date = models.DateField(null=True, blank=True)
    priority = models.CharField(
        max_length=8, choices=RequestPriority.choices, default=RequestPriority.MEDIUM
    )
    status = models.CharField(
        max_length=22, choices=RequestStatus.choices, default=RequestStatus.OPEN
    )
    response_version = models.ForeignKey(
        EvidenceVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "due_date", "-created_at"]
        permissions = [("review_evidencerequest", "Can review evidence request responses")]
        indexes = [
            models.Index(fields=["status", "due_date"]),
            models.Index(fields=["target_type", "target_id"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(target_type__isnull=True, target_id__isnull=True)
                | models.Q(target_type__isnull=False, target_id__isnull=False),
                name="evidence_request_target_complete",
            ),
            models.CheckConstraint(
                condition=~models.Q(status__in=["submitted", "accepted"])
                | models.Q(response_version__isnull=False),
                name="evidence_request_response_needs_version",
            ),
        ]

    def __str__(self) -> str:
        return self.title


class EvidenceRequestEvent(models.Model):
    """Append-only history of an evidence request."""

    class Action(models.TextChoices):
        CREATED = "created", _("Requested")
        SUBMITTED = "submitted", _("Response submitted")
        CORRECTION_REQUESTED = "correction_requested", _("Correction requested")
        ACCEPTED = "accepted", _("Accepted")
        REJECTED = "rejected", _("Rejected")
        CANCELLED = "cancelled", _("Cancelled")
        REASSIGNED = "reassigned", _("Reassigned")

    request = models.ForeignKey(EvidenceRequest, on_delete=models.PROTECT, related_name="events")
    action = models.CharField(max_length=22, choices=Action.choices)
    notes = models.TextField(blank=True)
    version = models.ForeignKey(
        EvidenceVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["request", "occurred_at", "id"]
        default_permissions = ("view",)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("History records cannot be deleted."))
