from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class Origin(models.TextChoices):
    SELF_EVALUATION = "self_evaluation", _("Self-evaluation")
    ACCREDITATION = "accreditation", _("High-quality accreditation")
    QUALIFIED_REGISTRATION = "qualified_registration", _("Qualified registration")
    CURRICULAR = "curricular", _("Curricular surveillance")
    LEARNING_OUTCOMES = "learning_outcomes", _("Learning-outcome assessment")
    INDICATOR = "indicator", _("Institutional indicator")
    OTHER = "other", _("Other")


class PlanStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    ACTIVE = "active", _("Active")
    CLOSED = "closed", _("Closed")
    CANCELLED = "cancelled", _("Cancelled")


class ActionStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    IN_PROGRESS = "in_progress", _("In progress")
    COMPLETED = "completed", _("Completed, awaiting verification")
    VERIFIED = "verified", _("Verified")
    CANCELLED = "cancelled", _("Cancelled")


FINAL_ACTION_STATUSES = (ActionStatus.VERIFIED, ActionStatus.CANCELLED)


class Priority(models.TextChoices):
    LOW = "low", _("Low")
    MEDIUM = "medium", _("Medium")
    HIGH = "high", _("High")


class ImprovementPlan(models.Model):
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    objectives = models.TextField(blank=True)
    expected_outcomes = models.TextField(blank=True)
    origin = models.CharField(max_length=30, choices=Origin.choices, default=Origin.OTHER)
    origin_reference = models.CharField(max_length=300, blank=True)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    responsible_person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    committee = models.ForeignKey(
        "organization.Committee", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=12, choices=PlanStatus.choices, default=PlanStatus.DRAFT)
    verification_required = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")), name="plan_valid_period"
            ),
        ]

    def __str__(self) -> str:
        return self.title


class Direction(models.TextChoices):
    INCREASE = "increase", _("Increase")
    DECREASE = "decrease", _("Decrease")
    MAINTAIN = "maintain", _("Maintain")
    QUALITATIVE = "qualitative", _("Qualitative change")


class EffectivenessJudgment(models.TextChoices):
    NOT_EVALUATED = "not_evaluated", _("Not evaluated")
    EFFECTIVE = "effective", _("Effective")
    PARTIALLY_EFFECTIVE = "partially_effective", _("Partially effective")
    NOT_EFFECTIVE = "not_effective", _("Not effective")
    INCONCLUSIVE = "inconclusive", _("Inconclusive")


class ImprovementObjective(models.Model):
    """What the plan must change, measured independently from whether the actions were done.
    Baseline and target describe the expected outcome; follow-up measurements and an approved
    effectiveness evaluation say whether it happened."""

    plan = models.ForeignKey(ImprovementPlan, on_delete=models.PROTECT, related_name="goals")
    description = models.TextField()
    source_finding = models.CharField(max_length=300, blank=True)
    expected_outcome = models.TextField(blank=True)
    indicator = models.ForeignKey(
        "indicators.IndicatorDefinition",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    unit_of_measure = models.CharField(max_length=60, blank=True)
    direction = models.CharField(
        max_length=12, choices=Direction.choices, default=Direction.INCREASE
    )
    baseline_value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    baseline_date = models.DateField(null=True, blank=True)
    baseline_description = models.TextField(blank=True)
    target_value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    follow_up_frequency = models.CharField(max_length=60, blank=True)
    effectiveness = models.CharField(
        max_length=20,
        choices=EffectivenessJudgment.choices,
        default=EffectivenessJudgment.NOT_EVALUATED,
    )
    replaces = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="replaced_by"
    )
    position = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["plan", "position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(direction="qualitative")
                | (models.Q(baseline_value__isnull=False) & models.Q(target_value__isnull=False)),
                name="improvement_objective_quantitative_has_baseline_target",
            )
        ]

    def __str__(self) -> str:
        return self.description[:80]


class OutcomeMeasurement(models.Model):
    """A follow-up measurement of an objective. Append-only."""

    objective = models.ForeignKey(
        ImprovementObjective, on_delete=models.PROTECT, related_name="measurements"
    )
    measured_on = models.DateField()
    value = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    qualitative_result = models.TextField(blank=True)
    evidence_version = models.ForeignKey(
        "evidence.EvidenceVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["objective", "measured_on", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(value__isnull=False) | ~models.Q(qualitative_result=""),
                name="improvement_measurement_has_result",
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("Measurements cannot be modified; record a new one."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Measurements cannot be deleted."))


class FollowUpDecision(models.TextChoices):
    CONTINUE = "continue", _("Continue")
    MODIFY = "modify", _("Modify")
    CLOSE = "close", _("Close")
    REPLACE = "replace", _("Replace with a new action")


class EffectivenessEvaluation(models.Model):
    """The formal judgment on whether an objective was achieved, separate from the actions'
    execution. Approved evaluations are immutable."""

    objective = models.ForeignKey(
        ImprovementObjective, on_delete=models.PROTECT, related_name="evaluations"
    )
    evaluated_on = models.DateField()
    methodology = models.TextField()
    analysis = models.TextField()
    unintended_consequences = models.TextField(blank=True)
    sustainability = models.TextField(blank=True)
    judgment = models.CharField(max_length=20, choices=EffectivenessJudgment.choices)
    decision = models.CharField(max_length=10, choices=FollowUpDecision.choices)
    status = models.CharField(
        max_length=10,
        choices=[("draft", _("Draft")), ("approved", _("Approved"))],
        default="draft",
    )
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["objective", "-evaluated_on", "-id"]
        permissions = [("approve_effectivenessevaluation", "Can approve effectiveness evaluations")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(judgment="not_evaluated"),
                name="improvement_evaluation_has_judgment",
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk:
            stored = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            if stored == "approved":
                raise ValidationError(_("An approved evaluation is immutable."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Evaluations cannot be deleted."))


class DeliverableStatus(models.TextChoices):
    NOT_APPLICABLE = "not_applicable", _("No deliverable")
    PENDING = "pending", _("Pending")
    SUBMITTED = "submitted", _("Submitted")
    ACCEPTED = "accepted", _("Accepted")
    REJECTED = "rejected", _("Rejected")


class ImprovementAction(models.Model):
    plan = models.ForeignKey(ImprovementPlan, on_delete=models.PROTECT, related_name="actions")
    objective = models.ForeignKey(
        ImprovementObjective,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="actions",
    )
    description = models.TextField()
    responsible_person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    deadline = models.DateField()
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    progress = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(
        max_length=12, choices=ActionStatus.choices, default=ActionStatus.PENDING
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    observations = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    resources = models.TextField(blank=True)
    budget = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    expected_deliverable = models.TextField(blank=True)
    deliverable_status = models.CharField(
        max_length=16, choices=DeliverableStatus.choices, default=DeliverableStatus.NOT_APPLICABLE
    )
    deliverable_version = models.ForeignKey(
        "evidence.EvidenceVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    deliverable_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["deadline", "id"]
        permissions = [("verify_improvementaction", "Can verify improvement actions")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(progress__lte=100), name="action_progress_max"
            ),
        ]

    def __str__(self) -> str:
        return self.description[:80]


class ProgressRecord(models.Model):
    """Append-only history of progress changes."""

    action = models.ForeignKey(ImprovementAction, on_delete=models.PROTECT, related_name="history")
    progress = models.PositiveSmallIntegerField()
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recorded_at", "-id"]
        default_permissions = ("view",)
