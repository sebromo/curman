from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class MeasurementType(models.TextChoices):
    COUNT = "count", _("Count")
    PERCENTAGE = "percentage", _("Percentage")
    RATE = "rate", _("Rate")
    AVERAGE = "average", _("Average")
    RATIO = "ratio", _("Ratio")
    CURRENCY = "currency", _("Currency")
    QUALITATIVE = "qualitative", _("Qualitative")


class Direction(models.TextChoices):
    HIGHER_IS_BETTER = "higher", _("Higher is better")
    LOWER_IS_BETTER = "lower", _("Lower is better")
    TARGET_RANGE = "range", _("Within a target range")
    NOT_APPLICABLE = "none", _("Not applicable")


class Frequency(models.TextChoices):
    MONTHLY = "monthly", _("Monthly")
    QUARTERLY = "quarterly", _("Quarterly")
    SEMESTER = "semester", _("Semester")
    ANNUAL = "annual", _("Annual")
    EVENT_BASED = "event_based", _("Event-based")
    OTHER = "other", _("Other")


class DefinitionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published")
    RETIRED = "retired", _("Retired")


class IndicatorDefinition(models.Model):
    code = models.SlugField(max_length=60)
    version = models.PositiveSmallIntegerField(default=1)
    name = models.CharField(max_length=200)
    definition = models.TextField()
    dimension = models.CharField(max_length=120)
    measurement_type = models.CharField(max_length=20, choices=MeasurementType.choices)
    unit = models.CharField(max_length=80)
    frequency = models.CharField(max_length=20, choices=Frequency.choices)
    source = models.TextField()
    population = models.TextField(blank=True)
    numerator_definition = models.TextField(blank=True)
    denominator_definition = models.TextField(blank=True)
    target = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    purpose = models.TextField(blank=True)
    direction = models.CharField(
        max_length=8, choices=Direction.choices, default=Direction.HIGHER_IS_BETTER
    )
    baseline_value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    baseline_period = models.CharField(max_length=40, blank=True)
    threshold_warning = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    threshold_critical = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    calculation_rules = models.TextField(blank=True)
    disaggregation = models.CharField(
        max_length=300, blank=True, help_text=_("Dimensions the data can be broken down by.")
    )
    framework_nodes = models.ManyToManyField(
        "regulatory_framework.FrameworkNode",
        blank=True,
        related_name="+",
        help_text=_("Factors, characteristics or aspects the indicator informs."),
    )
    responsible_person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="indicators"
    )
    effective_from = models.DateField()
    effective_until = models.DateField(null=True, blank=True)
    change_reason = models.TextField(blank=True)
    status = models.CharField(
        max_length=12, choices=DefinitionStatus.choices, default=DefinitionStatus.DRAFT
    )
    is_current = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["code", "-version"]
        permissions = [("publish_indicatordefinition", "Can publish indicator definitions")]
        constraints = [
            models.UniqueConstraint(
                fields=["code", "version"], name="indicator_definition_code_version_unique"
            ),
            models.UniqueConstraint(
                fields=["code"],
                condition=models.Q(is_current=True),
                name="indicator_definition_one_current_version",
            ),
            models.CheckConstraint(
                condition=models.Q(effective_until__isnull=True)
                | models.Q(effective_until__gte=models.F("effective_from")),
                name="indicator_definition_effective_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="indicator_definition_version_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(is_current=False) | models.Q(status="published"),
                name="indicator_definition_current_is_published",
            ),
        ]
        indexes = [models.Index(fields=["responsible_unit", "status"])]

    def __str__(self) -> str:
        return f"{self.code} v{self.version}: {self.name}"

    def clean(self) -> None:
        super().clean()
        if self.responsible_unit_id and not self.responsible_unit.is_active:
            raise ValidationError({"responsible_unit": _("The responsible unit is inactive.")})
        if self.measurement_type in {
            MeasurementType.PERCENTAGE,
            MeasurementType.RATE,
            MeasurementType.RATIO,
        } and not (self.numerator_definition.strip() and self.denominator_definition.strip()):
            raise ValidationError(
                {
                    "numerator_definition": _(
                        "Calculated indicators must define their numerator and denominator."
                    )
                }
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        if (
            self.pk
            and type(self)
            .objects.filter(pk=self.pk)
            .exclude(status=DefinitionStatus.DRAFT)
            .exists()
        ):
            raise ValidationError(_("Published or retired definitions cannot be edited."))
        super().save(*args, **kwargs)


class IndicatorObservation(models.Model):
    definition = models.ForeignKey(
        IndicatorDefinition, on_delete=models.PROTECT, related_name="observations"
    )
    period = models.CharField(max_length=40)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period", "definition__code", "responsible_unit"]
        constraints = [
            models.UniqueConstraint(
                fields=["definition", "period", "responsible_unit"],
                name="indicator_observation_unique_period_unit",
            )
        ]

    def __str__(self) -> str:
        return f"{self.definition.code} {self.period}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("An observation cannot be overwritten; add a revision."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Indicator observations cannot be deleted."))


class IndicatorObservationRevision(models.Model):
    observation = models.ForeignKey(
        IndicatorObservation, on_delete=models.PROTECT, related_name="revisions"
    )
    revision = models.PositiveSmallIntegerField()
    value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    qualitative_value = models.TextField(blank=True)
    numerator = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    denominator = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    source = models.TextField()
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-revision"]
        constraints = [
            models.UniqueConstraint(
                fields=["observation", "revision"], name="indicator_revision_unique_number"
            ),
            models.CheckConstraint(
                condition=models.Q(denominator__isnull=True) | models.Q(denominator__gt=0),
                name="indicator_revision_denominator_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(revision__gte=1), name="indicator_revision_number_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(value__isnull=False) | ~models.Q(qualitative_value=""),
                name="indicator_revision_has_value",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.observation} revision {self.revision}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("Observation revisions cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Observation revisions cannot be deleted."))


class ValidationDecision(models.TextChoices):
    VALIDATED = "validated", _("Validated")
    REJECTED = "rejected", _("Rejected (needs correction)")


class AlertLevel(models.TextChoices):
    NONE = "none", _("Within thresholds")
    WARNING = "warning", _("Warning")
    CRITICAL = "critical", _("Critical")


class ObservationValidation(models.Model):
    """Append-only data-quality decisions on an observation revision. The latest decision on
    the latest revision is the observation's data-quality status."""

    revision = models.ForeignKey(
        IndicatorObservationRevision, on_delete=models.PROTECT, related_name="validations"
    )
    decision = models.CharField(max_length=10, choices=ValidationDecision.choices)
    notes = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField(auto_now_add=True)
    # Threshold check made when the value was validated (see alerts.py); blank on rejections
    # and on validations recorded before alerts existed.
    alert_level = models.CharField(max_length=10, choices=AlertLevel.choices, blank=True)

    class Meta:
        ordering = ["revision", "-occurred_at", "-id"]
        permissions = [("validate_indicatorobservation", "Can validate indicator data")]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("History records cannot be deleted."))


class ImportStatus(models.TextChoices):
    PREVIEW = "preview", _("Preview")
    APPLIED = "applied", _("Applied")
    DISCARDED = "discarded", _("Discarded")


class ObservationImport(models.Model):
    """A validated CSV import: parsed and checked first (preview), applied all-or-nothing on
    confirmation. Applied imports are never undone by deletion; corrections are revisions."""

    definition = models.ForeignKey(
        IndicatorDefinition, on_delete=models.PROTECT, related_name="imports"
    )
    filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    status = models.CharField(
        max_length=10, choices=ImportStatus.choices, default=ImportStatus.PREVIEW
    )
    rows = models.JSONField(default=list)
    errors = models.JSONField(default=list)
    created_observations = models.JSONField(default=list)
    created_revisions = models.JSONField(default=list)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
