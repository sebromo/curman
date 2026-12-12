"""Data foundations of the regulatory framework engine.

Conventions (see docs/REGULATORY-FRAMEWORK.md):

* Regulatory content is data. No CNA/MEN requirement is defined in Python code.
* Primary text fields hold the original (Spanish) official wording. Fields suffixed ``_en`` are
  explicit, non-authoritative English translations and never replace the original.
* A published ``FrameworkVersion`` and its structure are immutable; changes require a new version.
* Nothing here is deleted by cascade: historical evaluations must stay reproducible.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _


class VerificationStatus(models.TextChoices):
    PENDING_VALIDATION = "pending_validation", _("Pending validation")
    INSTITUTIONALLY_VALIDATED = "institutionally_validated", _("Institutionally validated")
    OFFICIALLY_VERIFIED = "officially_verified", _("Officially verified")


class InstrumentType(models.TextChoices):
    LAW = "law", _("Law")
    DECREE = "decree", _("Decree")
    RESOLUTION = "resolution", _("Resolution")
    AGREEMENT = "agreement", _("Agreement")
    CIRCULAR = "circular", _("Circular")
    GUIDELINE = "guideline", _("Guideline")
    OTHER = "other", _("Other")


class LegalStatus(models.TextChoices):
    UNVERIFIED = "unverified", _("Unverified")
    IN_FORCE = "in_force", _("In force")
    SUPERSEDED = "superseded", _("Superseded")
    REPEALED = "repealed", _("Repealed")


class RelationType(models.TextChoices):
    AMENDS = "amends", _("Amends")
    REPEALS = "repeals", _("Repeals")
    REPLACES = "replaces", _("Replaces")
    SUPERSEDES = "supersedes", _("Supersedes")
    IMPLEMENTS = "implements", _("Implements")
    DEVELOPS = "develops", _("Develops")
    REFERENCES = "references", _("References")


class FrameworkDomain(models.TextChoices):
    CNA = "cna", _("CNA - High-quality accreditation")
    MEN = "men", _("MEN - Qualified registration")
    OTHER = "other", _("Other")


class VersionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    IN_REVIEW = "in_review", _("In review")
    PUBLISHED = "published", _("Published")
    SUPERSEDED = "superseded", _("Superseded")


class PublishedRecordError(ValidationError):
    """Raised when a published regulatory version or its structure is modified."""


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class RegulatoryInstrument(TimestampedModel):
    """A legal or official instrument (law, decree, agreement, guideline...) used as a source."""

    issuing_authority = models.CharField(_("issuing authority"), max_length=120)
    document_type = models.CharField(
        _("document type"), max_length=20, choices=InstrumentType.choices
    )
    number = models.CharField(_("number"), max_length=40, blank=True)
    year = models.PositiveSmallIntegerField(_("year"), null=True, blank=True)
    official_name = models.CharField(_("official name"), max_length=500)
    official_name_en = models.CharField(
        _("English translation of the name"), max_length=500, blank=True
    )
    summary = models.TextField(_("summary"), blank=True)
    summary_en = models.TextField(_("English translation of the summary"), blank=True)
    publication_date = models.DateField(_("publication date"), null=True, blank=True)
    effective_from = models.DateField(_("effective from"), null=True, blank=True)
    effective_until = models.DateField(_("effective until"), null=True, blank=True)
    source_url = models.URLField(_("official source URL"), max_length=500, blank=True)
    legal_status = models.CharField(
        _("legal status"),
        max_length=20,
        choices=LegalStatus.choices,
        default=LegalStatus.UNVERIFIED,
    )
    verification_status = models.CharField(
        _("verification status"),
        max_length=30,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_VALIDATION,
    )
    related_instruments = models.ManyToManyField(
        "self",
        through="InstrumentRelation",
        through_fields=("source", "target"),
        symmetrical=False,
        related_name="related_from",
        blank=True,
    )

    class Meta:
        ordering = ["-year", "issuing_authority", "number"]
        constraints = [
            models.UniqueConstraint(
                fields=["issuing_authority", "document_type", "number", "year"],
                condition=~models.Q(number=""),
                name="regulatory_instrument_unique_identity",
            ),
            models.CheckConstraint(
                condition=models.Q(effective_until__isnull=True)
                | models.Q(effective_from__isnull=True)
                | models.Q(effective_until__gte=models.F("effective_from")),
                name="regulatory_instrument_valid_period",
            ),
        ]

    def __str__(self) -> str:
        label = " ".join(
            part for part in (self.document_type, self.number, str(self.year or "")) if part
        )
        return f"{self.issuing_authority} {label}".strip()


class InstrumentRelation(TimestampedModel):
    """Directed relation: ``source`` amends/repeals/replaces/... ``target``."""

    source = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, related_name="outgoing_relations"
    )
    target = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, related_name="incoming_relations"
    )
    relation_type = models.CharField(max_length=20, choices=RelationType.choices)
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "target", "relation_type"], name="regulatory_relation_unique"
            ),
            models.CheckConstraint(
                condition=~models.Q(source=models.F("target")),
                name="regulatory_relation_not_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.source} {self.relation_type} {self.target}"


class RegulatoryFramework(TimestampedModel):
    """A family of evaluation structures (e.g. a CNA accreditation model) across its versions."""

    code = models.SlugField(_("code"), max_length=60, unique=True)
    domain = models.CharField(_("domain"), max_length=10, choices=FrameworkDomain.choices)
    name = models.CharField(_("name"), max_length=300)
    name_en = models.CharField(_("English translation of the name"), max_length=300, blank=True)
    description = models.TextField(_("description"), blank=True)
    description_en = models.TextField(_("English translation of the description"), blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.name


_LOCKED_STATUSES = {VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED}
_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    VersionStatus.DRAFT: {VersionStatus.DRAFT, VersionStatus.IN_REVIEW},
    VersionStatus.IN_REVIEW: {
        VersionStatus.IN_REVIEW,
        VersionStatus.DRAFT,
        VersionStatus.PUBLISHED,
    },
    VersionStatus.PUBLISHED: {VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED},
    VersionStatus.SUPERSEDED: {VersionStatus.SUPERSEDED},
}
_CONTENT_FIELDS = (
    "framework_id",
    "label",
    "description",
    "description_en",
    "transitional_provisions",
    "effective_from",
    "verification_status",
    "supersedes_id",
    "published_at",
    "published_by_id",
)


class FrameworkVersion(TimestampedModel):
    """A verified, dated version of a framework. Published versions are immutable."""

    framework = models.ForeignKey(
        RegulatoryFramework, on_delete=models.PROTECT, related_name="versions"
    )
    label = models.CharField(_("version label"), max_length=60)
    description = models.TextField(_("description"), blank=True)
    description_en = models.TextField(_("English translation of the description"), blank=True)
    transitional_provisions = models.TextField(_("transitional provisions"), blank=True)
    instruments = models.ManyToManyField(
        RegulatoryInstrument, related_name="framework_versions", blank=True
    )
    status = models.CharField(
        max_length=12, choices=VersionStatus.choices, default=VersionStatus.DRAFT
    )
    verification_status = models.CharField(
        _("verification status"),
        max_length=30,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_VALIDATION,
    )
    effective_from = models.DateField(_("effective from"), null=True, blank=True)
    effective_until = models.DateField(_("effective until"), null=True, blank=True)
    supersedes = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="superseded_by",
    )
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )

    class Meta:
        ordering = ["framework__code", "-effective_from", "label"]
        permissions = [("publish_frameworkversion", "Can publish framework versions")]
        constraints = [
            models.UniqueConstraint(
                fields=["framework", "label"], name="framework_version_unique_label"
            ),
            models.CheckConstraint(
                condition=models.Q(effective_until__isnull=True)
                | models.Q(effective_from__isnull=True)
                | models.Q(effective_until__gte=models.F("effective_from")),
                name="framework_version_valid_period",
            ),
            models.CheckConstraint(
                condition=~models.Q(status__in=[VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED])
                | (
                    models.Q(published_at__isnull=False, effective_from__isnull=False)
                    & ~models.Q(verification_status=VerificationStatus.PENDING_VALIDATION)
                ),
                name="framework_version_published_requires_validation",
            ),
            models.CheckConstraint(
                condition=~models.Q(supersedes=models.F("id")),
                name="framework_version_not_self_superseding",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.framework.code} {self.label}"

    @property
    def is_locked(self) -> bool:
        return self.status in _LOCKED_STATUSES

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            if self.pk:
                original = type(self).objects.select_for_update().filter(pk=self.pk).first()
                if original is not None:
                    self._assert_change_allowed(original)
            super().save(*args, **kwargs)

    def _assert_change_allowed(self, original: FrameworkVersion) -> None:
        if self.status not in _ALLOWED_TRANSITIONS[original.status]:
            raise PublishedRecordError(
                _("A %(old)s version cannot become %(new)s.")
                % {"old": original.status, "new": self.status}
            )
        if not original.is_locked:
            return
        changed = [f for f in _CONTENT_FIELDS if getattr(self, f) != getattr(original, f)]
        if (
            self.effective_until != original.effective_until
            and self.status != VersionStatus.SUPERSEDED
        ):
            changed.append("effective_until")
        if changed:
            raise PublishedRecordError(
                _("A published version is immutable; changed fields: %(fields)s.")
                % {"fields": ", ".join(changed)}
            )

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        if self.is_locked:
            raise PublishedRecordError(_("A published version cannot be deleted."))
        return super().delete(*args, **kwargs)


class FrameworkNodeType(TimestampedModel):
    """Data-defined level of a framework's hierarchy (e.g. factor, characteristic, aspect)."""

    framework = models.ForeignKey(
        RegulatoryFramework, on_delete=models.PROTECT, related_name="node_types"
    )
    code = models.SlugField(max_length=60)
    name = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    level = models.PositiveSmallIntegerField(
        help_text=_("Depth in the hierarchy; 0 is the top level.")
    )

    class Meta:
        ordering = ["framework", "level"]
        constraints = [
            models.UniqueConstraint(
                fields=["framework", "code"], name="framework_node_type_unique_code"
            ),
            models.UniqueConstraint(
                fields=["framework", "level"], name="framework_node_type_unique_level"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.framework.code}: {self.name}"


class FrameworkNode(TimestampedModel):
    """An element of a framework version's structure, traceable to its official source."""

    version = models.ForeignKey(FrameworkVersion, on_delete=models.PROTECT, related_name="nodes")
    node_type = models.ForeignKey(FrameworkNodeType, on_delete=models.PROTECT, related_name="+")
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    code = models.CharField(max_length=60)
    name = models.CharField(max_length=500)
    name_en = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    description_en = models.TextField(blank=True)
    position = models.PositiveIntegerField(default=0)
    source_instrument = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    source_reference = models.CharField(
        max_length=200, blank=True, help_text=_("Article, annex, page or section of the source.")
    )
    verification_status = models.CharField(
        max_length=30,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_VALIDATION,
    )

    class Meta:
        ordering = ["version", "position", "code"]
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="framework_node_unique_code"),
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("id")), name="framework_node_not_own_parent"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def clean(self) -> None:
        if self.node_type.framework_id != self.version.framework_id:
            raise ValidationError(_("The node type belongs to a different framework."))
        if self.parent_id is None:
            return
        parent = self.parent
        if parent is None:
            return
        if parent.version_id != self.version_id:
            raise ValidationError(_("The parent node belongs to a different version."))
        if parent.node_type.level >= self.node_type.level:
            raise ValidationError(_("A node must be at a deeper level than its parent."))

    def save(self, *args: Any, **kwargs: Any) -> None:
        self._assert_version_editable()
        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        self._assert_version_editable()
        return super().delete(*args, **kwargs)

    def _assert_version_editable(self) -> None:
        # Read the stored status: the in-memory version instance may be stale.
        stored_status = FrameworkVersion.objects.values_list("status", flat=True).get(
            pk=self.version_id
        )
        if stored_status != VersionStatus.DRAFT:
            raise PublishedRecordError(
                _("The structure can only be edited while the version is a draft.")
            )
