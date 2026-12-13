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
from django.core.exceptions import ImproperlyConfigured, ValidationError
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


_VERIFICATION_RANK = {
    "pending_validation": 0,
    "institutionally_validated": 1,
    "officially_verified": 2,
}


def required_verification() -> str:
    """The configured minimum level (settings.REGULATORY_MIN_VERIFICATION)."""
    level = settings.REGULATORY_MIN_VERIFICATION
    if level not in ("institutionally_validated", "officially_verified"):
        raise ImproperlyConfigured(
            "CURMAN_REGULATORY_MIN_VERIFICATION must be institutionally_validated or "
            "officially_verified."
        )
    return str(level)


def meets_verification_standard(status: str) -> bool:
    return _VERIFICATION_RANK.get(status, -1) >= _VERIFICATION_RANK[required_verification()]


class RuleBasis(models.TextChoices):
    TEXT = "text", _("Direct reading of the source text")
    INTERPRETATION = "interpretation", _("Institutional interpretation")


class SourceKind(models.TextChoices):
    """What kind of authority an instrument carries (not how well it has been checked)."""

    OFFICIAL_INSTRUMENT = "official_instrument", _("Official regulatory instrument")
    OFFICIAL_GUIDANCE = "official_guidance", _("Official interpretation or guidance")
    INSTITUTIONAL_INTERPRETATION = (
        "institutional_interpretation",
        _("Institutional interpretation"),
    )


class AccessKind(models.TextChoices):
    """Where a copy of an instrument was consulted."""

    OFFICIAL_PUBLISHER = "official_publisher", _("Official publisher (issuing authority)")
    OFFICIAL_COMPILATION = "official_compilation", _("Official legal compilation")
    SECONDARY_COPY = "secondary_copy", _("Secondary copy (non-official)")


class SubjectKind(models.TextChoices):
    PROGRAM = "program", _("Academic program")
    INSTITUTION = "institution", _("Institution")
    ANY = "any", _("Any")


class DateBasis(models.TextChoices):
    FILING_DATE = "filing_date", _("Filing date")
    PROCESS_START_DATE = "process_start_date", _("Process start date")


class RuleEffect(models.TextChoices):
    MANDATORY = "mandatory", _("Mandatory")
    OPTIONAL = "optional", _("Optional (institution may choose)")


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
    issue_date = models.DateField(_("issue date"), null=True, blank=True)
    publication_date = models.DateField(_("publication date"), null=True, blank=True)
    gazette_reference = models.CharField(
        _("official gazette reference"), max_length=200, blank=True
    )
    effective_from = models.DateField(_("effective from"), null=True, blank=True)
    effective_until = models.DateField(_("effective until"), null=True, blank=True)
    source_url = models.URLField(_("official source URL"), max_length=500, blank=True)
    source_kind = models.CharField(
        _("source kind"),
        max_length=30,
        choices=SourceKind.choices,
        default=SourceKind.OFFICIAL_INSTRUMENT,
    )
    provenance_notes = models.TextField(
        _("provenance notes"),
        blank=True,
        help_text=_("What was checked, discrepancies between sources and open questions."),
    )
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
        # The type is shown with its translated label (e.g. "Acuerdo"), never the stored code.
        kind = str(self.get_document_type_display()) if self.document_type else ""
        label = " ".join(part for part in (kind, self.number, str(self.year or "")) if part)
        return f"{self.issuing_authority} {label}".strip()


class InstrumentSource(TimestampedModel):
    """A place where the instrument's text was consulted (traceability of the loaded data)."""

    instrument = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, related_name="sources"
    )
    url = models.URLField(max_length=500)
    publisher = models.CharField(max_length=200, blank=True)
    access_kind = models.CharField(max_length=30, choices=AccessKind.choices)
    accessed_on = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["instrument", "access_kind", "url"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "url"], name="regulatory_instrument_source_unique"
            )
        ]

    def __str__(self) -> str:
        return self.url


_DOCUMENT_FIXED_FIELDS = (
    "instrument_id",
    "storage_path",
    "original_filename",
    "content_type",
    "size",
    "sha256",
    "access_kind",
    "publisher",
    "source_url",
    "accessed_on",
    "uploaded_by_id",
)


class InstrumentDocument(models.Model):
    """A stored copy of an instrument's text, kept with its checksum (document integrity).

    The file and its provenance never change after upload. A reviewer records once that the
    complete original wording, dates and legal status were checked against this copy; that
    verification cannot be withdrawn or edited. A different copy is a new document.
    """

    instrument = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, related_name="documents"
    )
    storage_path = models.CharField(max_length=200, editable=False)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    access_kind = models.CharField(_("obtained from"), max_length=30, choices=AccessKind.choices)
    publisher = models.CharField(_("publisher"), max_length=200)
    source_url = models.URLField(_("source URL"), max_length=500, blank=True)
    accessed_on = models.DateField(_("accessed on"))
    notes = models.TextField(_("notes"), blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verification_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["instrument", "-uploaded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "sha256"], name="instrument_document_unique_content"
            ),
            models.CheckConstraint(
                condition=models.Q(verified_by__isnull=True, verified_at__isnull=True)
                | models.Q(verified_by__isnull=False, verified_at__isnull=False),
                name="instrument_document_verification_complete",
            ),
            models.CheckConstraint(
                condition=models.Q(sha256__regex=r"^[0-9a-f]{64}$"),
                name="instrument_document_sha256_format",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.instrument} - {self.original_filename}"

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    @property
    def is_official_copy(self) -> bool:
        return self.access_kind in (AccessKind.OFFICIAL_PUBLISHER, AccessKind.OFFICIAL_COMPILATION)

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            if self.pk:
                original = type(self).objects.select_for_update().filter(pk=self.pk).first()
                if original is not None:
                    changed = [
                        f
                        for f in _DOCUMENT_FIXED_FIELDS
                        if getattr(self, f) != getattr(original, f)
                    ]
                    if original.verified_at is not None and (
                        self.verified_at != original.verified_at
                        or self.verified_by_id != original.verified_by_id
                        or self.verification_notes != original.verification_notes
                    ):
                        changed.append("verification")
                    if changed:
                        raise PublishedRecordError(
                            _("A source document cannot be modified; changed fields: %(fields)s.")
                            % {"fields": ", ".join(changed)}
                        )
            super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PublishedRecordError(_("Source documents cannot be deleted."))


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


class ProcessType(TimestampedModel):
    """A kind of quality-assurance procedure (e.g. accreditation renewal) — data, not code."""

    code = models.SlugField(_("code"), max_length=60, unique=True)
    domain = models.CharField(_("domain"), max_length=10, choices=FrameworkDomain.choices)
    name = models.CharField(_("name"), max_length=300)
    name_en = models.CharField(_("English translation of the name"), max_length=300, blank=True)
    description = models.TextField(_("description"), blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["domain", "code"]

    def __str__(self) -> str:
        return self.name


_RULE_CONTENT_FIELDS = (
    "code",
    "process_type_id",
    "framework_version_id",
    "subject_kind",
    "date_basis",
    "applies_from",
    "applies_until",
    "effect",
    "priority",
    "source_instrument_id",
    "source_reference",
    "basis",
)


class ApplicabilityRule(TimestampedModel):
    """States which framework version governs a process, by process type, subject and date.

    Rules are data traceable to a source. Once validated, their content is frozen: a change
    requires a new rule (the old one is deactivated), so earlier resolutions stay explainable.
    """

    code = models.SlugField(_("code"), max_length=80, unique=True)
    process_type = models.ForeignKey(
        ProcessType, on_delete=models.PROTECT, related_name="applicability_rules"
    )
    framework_version = models.ForeignKey(
        FrameworkVersion, on_delete=models.PROTECT, related_name="applicability_rules"
    )
    subject_kind = models.CharField(
        max_length=12, choices=SubjectKind.choices, default=SubjectKind.ANY
    )
    date_basis = models.CharField(
        max_length=20, choices=DateBasis.choices, default=DateBasis.FILING_DATE
    )
    applies_from = models.DateField(null=True, blank=True)
    applies_until = models.DateField(null=True, blank=True)
    effect = models.CharField(max_length=12, choices=RuleEffect.choices)
    priority = models.PositiveSmallIntegerField(
        default=100, help_text=_("Lower numbers win when several mandatory rules match.")
    )
    source_instrument = models.ForeignKey(
        RegulatoryInstrument, on_delete=models.PROTECT, related_name="applicability_rules"
    )
    source_reference = models.CharField(max_length=200, blank=True)
    basis = models.CharField(
        max_length=20,
        choices=RuleBasis.choices,
        default=RuleBasis.INTERPRETATION,
        help_text=_("Whether the rule restates the source text or interprets it."),
    )
    notes = models.TextField(blank=True)
    notes_en = models.TextField(blank=True)
    verification_status = models.CharField(
        max_length=30,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING_VALIDATION,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["process_type", "priority", "applies_from"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(applies_until__isnull=True)
                | models.Q(applies_from__isnull=True)
                | models.Q(applies_until__gte=models.F("applies_from")),
                name="applicability_rule_valid_period",
            ),
        ]

    def __str__(self) -> str:
        return self.code

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            if self.pk:
                original = type(self).objects.select_for_update().filter(pk=self.pk).first()
                if (
                    original is not None
                    and original.verification_status != VerificationStatus.PENDING_VALIDATION
                ):
                    changed = [
                        f for f in _RULE_CONTENT_FIELDS if getattr(self, f) != getattr(original, f)
                    ]
                    if changed:
                        raise PublishedRecordError(
                            _("A validated rule is immutable; changed fields: %(fields)s.")
                            % {"fields": ", ".join(changed)}
                        )
            super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PublishedRecordError(_("Applicability rules are deactivated, never deleted."))


class AppendOnlyModel(models.Model):
    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk and type(self)._default_manager.filter(pk=self.pk).exists():
            raise PublishedRecordError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PublishedRecordError(_("History records cannot be deleted."))


def _exactly_one(*fields: str) -> models.Q:
    terms = []
    for chosen in fields:
        term = models.Q(**{f"{chosen}__isnull": False})
        for other in fields:
            if other != chosen:
                term &= models.Q(**{f"{other}__isnull": True})
        terms.append(term)
    condition = terms[0]
    for term in terms[1:]:
        condition |= term
    return condition


class ImportStatus(models.TextChoices):
    APPLIED = "applied", _("Applied")
    UNCHANGED = "unchanged", _("No changes (already imported)")


class ImportBatch(AppendOnlyModel):
    """One run of a regulatory dataset import: what file, by whom, and what it changed."""

    dataset_code = models.SlugField(max_length=80)
    dataset_version = models.CharField(max_length=40)
    file_name = models.CharField(max_length=300)
    sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=ImportStatus.choices)
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    imported_at = models.DateTimeField(auto_now_add=True)
    counts = models.JSONField(default=dict)
    changes = models.JSONField(default=list)
    conflicts = models.JSONField(default=list)

    class Meta:
        ordering = ["-imported_at"]
        permissions = [("import_dataset", "Can import regulatory datasets")]

    def __str__(self) -> str:
        return f"{self.dataset_code} {self.dataset_version} ({self.imported_at:%Y-%m-%d})"


class VerificationEvent(AppendOnlyModel):
    """Append-only history of verification-status changes of regulatory content."""

    instrument = models.ForeignKey(
        RegulatoryInstrument,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_events",
    )
    version = models.ForeignKey(
        FrameworkVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_events",
    )
    node = models.ForeignKey(
        FrameworkNode,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_events",
    )
    rule = models.ForeignKey(
        ApplicabilityRule,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="verification_events",
    )
    from_status = models.CharField(max_length=30, choices=VerificationStatus.choices)
    to_status = models.CharField(max_length=30, choices=VerificationStatus.choices)
    notes = models.TextField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        permissions = [
            ("validate_content", "Can validate regulatory content"),
            ("verify_officially", "Can mark regulatory content as officially verified"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=_exactly_one("instrument", "version", "node", "rule"),
                name="verification_event_single_target",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.from_status} → {self.to_status}"


class ResolutionRecord(AppendOnlyModel):
    """A stored applicability answer: the question, the answer and its full basis, as computed at
    that moment. Later changes to rules or statuses never alter it (append-only)."""

    process_type = models.ForeignKey(ProcessType, on_delete=models.PROTECT, related_name="+")
    reference_date = models.DateField()
    as_of = models.DateField()
    subject_kind = models.CharField(max_length=20, choices=SubjectKind.choices)
    date_basis = models.CharField(max_length=20, choices=DateBasis.choices)
    include_unvalidated = models.BooleanField(default=False)
    min_verification = models.CharField(max_length=40)
    outcome = models.CharField(max_length=20)
    version = models.ForeignKey(
        FrameworkVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    provisional = models.BooleanField(default=False)
    interpretive = models.BooleanField(default=False)
    subject_reference = models.CharField(
        max_length=200, blank=True, help_text=_("What the question was about, e.g. a program.")
    )
    purpose = models.TextField(blank=True)
    snapshot = models.JSONField(help_text=_("Full engine answer at the time it was recorded."))
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    outcome__in=["resolved", "choice_required", "ambiguous", "no_rule"]
                ),
                name="regulatory_resolution_outcome_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(outcome="resolved", version__isnull=False)
                | ~models.Q(outcome="resolved"),
                name="regulatory_resolution_resolved_has_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.process_type_id} {self.reference_date} → {self.outcome}"
