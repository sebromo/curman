"""Quality-assurance processes: self-evaluation, high-quality accreditation (CNA) and qualified
registration (MEN). The procedures themselves (which framework version, which requirements) are
regulatory data; this module tracks one institution's process through its lifecycle."""

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class ProcessKind(models.TextChoices):
    SELF_EVALUATION = "self_evaluation", _("Self-evaluation")
    ACCREDITATION = "accreditation", _("High-quality accreditation (CNA)")
    QUALIFIED_REGISTRATION = "qualified_registration", _("Qualified registration (MEN)")


EXTERNAL_KINDS = (ProcessKind.ACCREDITATION, ProcessKind.QUALIFIED_REGISTRATION)


class SubjectKind(models.TextChoices):
    PROGRAM = "program", _("Academic program")
    INSTITUTION = "institution", _("Institution")


class ProcessStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PLANNING = "planning", _("Planning")
    ACTIVE = "active", _("Active")
    EVIDENCE_COLLECTION = "evidence_collection", _("Evidence collection")
    EVALUATION = "evaluation", _("Evaluation")
    CONSOLIDATION = "consolidation", _("Consolidation")
    REVIEW = "review", _("Review")
    APPROVED = "approved", _("Approved")
    SUBMITTED = "submitted", _("Submitted (external procedure)")
    CLOSED = "closed", _("Closed")
    ARCHIVED = "archived", _("Archived")
    CANCELLED = "cancelled", _("Cancelled")


# After approval the content (requirements, findings, pin) is frozen.
LOCKED_STATUSES = frozenset(
    {
        ProcessStatus.APPROVED,
        ProcessStatus.SUBMITTED,
        ProcessStatus.CLOSED,
        ProcessStatus.ARCHIVED,
        ProcessStatus.CANCELLED,
    }
)
PIN_EDITABLE_STATUSES = frozenset({ProcessStatus.DRAFT, ProcessStatus.PLANNING})


class QualityProcess(models.Model):
    kind = models.CharField(_("kind"), max_length=30, choices=ProcessKind.choices)
    process_type = models.ForeignKey(
        "regulatory_framework.ProcessType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("The external procedure (required for accreditation and registration)."),
    )
    subject_kind = models.CharField(_("subject"), max_length=20, choices=SubjectKind.choices)
    program = models.ForeignKey(
        "curriculum.AcademicProgram",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    period = models.ForeignKey(
        "organization.AcademicPeriod",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    name = models.CharField(_("name"), max_length=300)
    description = models.TextField(_("description"), blank=True)
    reference_date = models.DateField(
        _("reference date"),
        null=True,
        blank=True,
        help_text=_("Planned or actual filing date; decides the applicable framework version."),
    )
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    observation_start = models.DateField(null=True, blank=True)
    observation_end = models.DateField(null=True, blank=True)

    framework_version = models.ForeignKey(
        "regulatory_framework.FrameworkVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    pin_resolution = models.ForeignKey(
        "regulatory_framework.ResolutionRecord",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    pin_provisional = models.BooleanField(
        default=False,
        help_text=_("The pinned version is not published or the answer was provisional."),
    )
    pin_reason = models.TextField(blank=True)
    evaluation_model = models.ForeignKey(
        "evaluation_engine.EvaluationModel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    evaluation = models.ForeignKey(
        "evaluation_engine.Evaluation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    status = models.CharField(
        max_length=24, choices=ProcessStatus.choices, default=ProcessStatus.DRAFT
    )
    submitted_on = models.DateField(null=True, blank=True)
    external_reference = models.CharField(
        _("external filing reference"), max_length=120, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("approve_qualityprocess", "Can approve quality processes"),
            ("transition_qualityprocess", "Can move quality processes through their lifecycle"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(subject_kind="institution", program__isnull=True)
                | models.Q(subject_kind="program", program__isnull=False),
                name="quality_process_subject_matches_program",
            ),
            models.CheckConstraint(
                condition=models.Q(kind="self_evaluation") | models.Q(process_type__isnull=False),
                name="quality_process_external_needs_type",
            ),
            models.CheckConstraint(
                condition=models.Q(planned_end__isnull=True)
                | models.Q(planned_start__isnull=True)
                | models.Q(planned_end__gte=models.F("planned_start")),
                name="quality_process_planned_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(observation_end__isnull=True)
                | models.Q(observation_start__isnull=True)
                | models.Q(observation_end__gte=models.F("observation_start")),
                name="quality_process_observation_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=ProcessStatus.values),
                name="quality_process_status_valid",
            ),
        ]
        indexes = [models.Index(fields=["kind", "status"])]

    def __str__(self) -> str:
        return self.name

    @property
    def is_locked(self) -> bool:
        return self.status in LOCKED_STATUSES


class ProcessRelationType(models.TextChoices):
    CONTINUITY = "continuity", _("Continues a previous process")
    RENEWAL = "renewal", _("Prepares a renewal")
    REFERENCE = "reference", _("Uses as reference")


class QualityProcessRelation(models.Model):
    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="previous_process_links"
    )
    previous_process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="next_process_links"
    )
    relation_type = models.CharField(max_length=16, choices=ProcessRelationType.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["previous_process__created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["process", "previous_process"], name="quality_process_relation_unique"
            ),
            models.CheckConstraint(
                condition=~models.Q(process=models.F("previous_process")),
                name="quality_process_relation_not_self",
            ),
        ]


class StatusChange(models.Model):
    """Append-only lifecycle history."""

    process = models.ForeignKey(QualityProcess, on_delete=models.PROTECT, related_name="history")
    from_status = models.CharField(max_length=24, choices=ProcessStatus.choices)
    to_status = models.CharField(max_length=24, choices=ProcessStatus.choices)
    notes = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        default_permissions = ("view",)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("History records cannot be deleted."))


def ensure_process_editable(process_id: int) -> None:
    status = QualityProcess.objects.values_list("status", flat=True).get(pk=process_id)
    if status in LOCKED_STATUSES:
        raise ValidationError(
            _("The process is %(status)s; its content can no longer change.")
            % {"status": ProcessStatus(status).label}
        )


class ParticipantRole(models.TextChoices):
    COORDINATOR = "coordinator", _("Coordinator")
    MEMBER = "member", _("Committee member")
    EVALUATOR = "evaluator", _("Evaluator")
    REVIEWER = "reviewer", _("Reviewer")
    INFORMANT = "informant", _("Informant (students, graduates, employers…)")
    EXTERNAL_PEER = "external_peer", _("External peer")


class Participant(models.Model):
    """Participation in a process. It does not grant platform permissions."""

    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="participants"
    )
    person = models.ForeignKey("organization.Person", on_delete=models.PROTECT, related_name="+")
    role = models.CharField(max_length=20, choices=ParticipantRole.choices)
    responsibilities = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["process", "role", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["process", "person", "role"], name="quality_participant_unique_role"
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(start_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="quality_participant_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.person} ({self.role})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_process_editable(self.process_id)
        super().save(*args, **kwargs)


class RequirementStatus(models.TextChoices):
    NOT_STARTED = "not_started", _("Not started")
    IN_PROGRESS = "in_progress", _("In progress")
    READY = "ready", _("Ready")
    NOT_APPLICABLE = "not_applicable", _("Not applicable")


class Requirement(models.Model):
    """One element of the pinned framework version (factor, characteristic, condition…) as it is
    worked on in this process. Code and name are copied so the record survives on its own."""

    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="requirements"
    )
    framework_node = models.ForeignKey(
        "regulatory_framework.FrameworkNode", on_delete=models.PROTECT, related_name="+"
    )
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    code = models.CharField(max_length=60)
    name = models.CharField(max_length=500)
    depth = models.PositiveSmallIntegerField(default=0)
    position = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=RequirementStatus.choices, default=RequirementStatus.NOT_STARTED
    )
    responsible = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    notes = models.TextField(blank=True)
    not_applicable_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["process", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["process", "framework_node"], name="quality_requirement_unique_node"
            ),
            models.CheckConstraint(
                condition=~models.Q(status="not_applicable") | ~models.Q(not_applicable_reason=""),
                name="quality_requirement_na_needs_reason",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_process_editable(self.process_id)
        super().save(*args, **kwargs)


class FindingKind(models.TextChoices):
    STRENGTH = "strength", _("Strength")
    WEAKNESS = "weakness", _("Weakness / improvement opportunity")
    RECOMMENDATION = "recommendation", _("External recommendation")
    OBSERVATION = "observation", _("Observation")


class FindingSource(models.TextChoices):
    SELF_EVALUATION = "self_evaluation", _("Self-evaluation")
    PEER_VISIT = "peer_visit", _("Peer visit")
    EXTERNAL_DECISION = "external_decision", _("External decision")


class Finding(models.Model):
    process = models.ForeignKey(QualityProcess, on_delete=models.PROTECT, related_name="findings")
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, null=True, blank=True, related_name="findings"
    )
    kind = models.CharField(max_length=20, choices=FindingKind.choices)
    source = models.CharField(
        max_length=20, choices=FindingSource.choices, default=FindingSource.SELF_EVALUATION
    )
    description = models.TextField()
    improvement_plan = models.ForeignKey(
        "improvement_plans.ImprovementPlan",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    improvement_action = models.ForeignKey(
        "improvement_plans.ImprovementAction",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["process", "kind", "id"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.description[:60]}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        # External recommendations arrive after submission; everything else is frozen.
        if self.source != FindingSource.EXTERNAL_DECISION:
            ensure_process_editable(self.process_id)
        super().save(*args, **kwargs)


class DecisionOutcome(models.TextChoices):
    GRANTED = "granted", _("Granted")
    RENEWED = "renewed", _("Renewed")
    DENIED = "denied", _("Denied")
    OTHER = "other", _("Other (see notes)")


class ExternalDecision(models.Model):
    """The authority's decision (CNA/MEN resolution) as recorded by the institution. CurMan does
    not file anything with external systems; submissions happen outside and are recorded here."""

    process = models.OneToOneField(
        QualityProcess, on_delete=models.PROTECT, related_name="decision"
    )
    outcome = models.CharField(max_length=10, choices=DecisionOutcome.choices)
    resolution_number = models.CharField(max_length=60, blank=True)
    resolution_date = models.DateField()
    valid_years = models.PositiveSmallIntegerField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_until__isnull=True)
                | models.Q(valid_until__gte=models.F("resolution_date")),
                name="quality_decision_validity_after_resolution",
            ),
            models.CheckConstraint(
                condition=models.Q(valid_years__isnull=True) | models.Q(valid_years__lte=20),
                name="quality_decision_valid_years_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_outcome_display()} {self.resolution_number}"
