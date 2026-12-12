from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Origin(models.TextChoices):
    SELF_EVALUATION = "self_evaluation", _("Self-evaluation")
    ACCREDITATION = "accreditation", _("High-quality accreditation")
    QUALIFIED_REGISTRATION = "qualified_registration", _("Qualified registration")
    CURRICULAR = "curricular", _("Curricular surveillance")
    LEARNING_OUTCOMES = "learning_outcomes", _("RAP/RAA evaluation")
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


class ImprovementAction(models.Model):
    plan = models.ForeignKey(ImprovementPlan, on_delete=models.PROTECT, related_name="actions")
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
