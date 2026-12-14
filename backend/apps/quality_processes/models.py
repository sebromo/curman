"""Quality-assurance processes: self-evaluation, high-quality accreditation (CNA) and qualified
registration (MEN). The procedures themselves (which framework version, which requirements) are
regulatory data; this module tracks one institution's process through its lifecycle."""

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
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

    judgment_depth = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text=_(
            "Depth of the requirement tree (0 = top level) at which an approved formal judgment "
            "is required before review. Empty: judgments are optional. An institutional decision."
        ),
    )
    objectives = models.TextField(blank=True)
    cutoff_date = models.DateField(
        null=True, blank=True, help_text=_("Data cutoff date for the evaluation.")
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

    @property
    def is_archived(self) -> bool:
        """Read by other modules (e.g. evidence links) that must not touch an archived record."""
        return self.status == ProcessStatus.ARCHIVED

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Archiving itself saves a closed process; an archived one never changes again.
        if self.pk is not None:
            ensure_not_archived(self.pk)
        super().save(*args, **kwargs)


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


def ensure_not_archived(process_id: int | None) -> None:
    """An archived process is the institution's formal academic record: nothing under it
    changes any more (see signals.py, which applies this to every record of the process)."""
    if process_id is None:
        return
    status = QualityProcess.objects.filter(pk=process_id).values_list("status", flat=True).first()
    if status == ProcessStatus.ARCHIVED:
        raise ValidationError(_("The process is archived; its record is read-only."))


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
        ensure_not_archived(self.process_id)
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

    @property
    def is_archived(self) -> bool:
        return self.process.is_archived

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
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

    @property
    def is_archived(self) -> bool:
        return self.process.is_archived

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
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

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        super().save(*args, **kwargs)


# --- Configuration snapshot ------------------------------------------------------------------


class ProcessSnapshot(models.Model):
    """Frozen copy of the configuration a process worked with, taken at activation and at
    approval. Later edits to models, frameworks, periods or people never rewrite it."""

    class Moment(models.TextChoices):
        ACTIVATION = "activation", _("Activation")
        APPROVAL = "approval", _("Approval")
        CORRECTION = "correction", _("Authorized correction")

    process = models.ForeignKey(QualityProcess, on_delete=models.PROTECT, related_name="snapshots")
    moment = models.CharField(max_length=12, choices=Moment.choices)
    data = models.JSONField()
    reason = models.TextField(blank=True)
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    taken_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["process", "-taken_at", "-id"]
        default_permissions = ("view",)

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        if not self._state.adding:
            raise ValidationError(_("Snapshots cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Snapshots cannot be deleted."))


# --- Individual assessments, deliberation and formal judgments --------------------------------
#
# Individual valuations, committee deliberation and the formal academic judgment are three
# different records. Nothing in CurMan derives a judgment from individual values: summaries are
# shown to inform the deliberation, and the judgment is written and approved by people.


class AssessmentAssignment(models.Model):
    """Who must assess what. Without requirement it covers the whole process; with one, that
    requirement and its descendants. Once a process has active assignments, only assigned people
    can record individual assessments. Ended, never deleted."""

    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="assessment_assignments"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    assessor = models.ForeignKey("organization.Person", on_delete=models.PROTECT, related_name="+")
    due_date = models.DateField(null=True, blank=True)
    instructions = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["process", "assigned_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["process", "requirement", "assessor"],
                condition=models.Q(is_active=True),
                nulls_distinct=False,
                name="quality_assessment_assignment_unique_active",
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        super().save(*args, **kwargs)


class AssessmentStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    SUBMITTED = "submitted", _("Submitted")
    REVISION_REQUESTED = "revision_requested", _("Revision requested")
    WITHDRAWN = "withdrawn", _("Withdrawn")


class IndividualAssessment(models.Model):
    """One person's valuation of one requirement, with arguments. Never a committee decision."""

    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="individual_assessments"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, related_name="individual_assessments"
    )
    assessor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assessor_person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(
        max_length=20, choices=AssessmentStatus.choices, default=AssessmentStatus.DRAFT
    )
    value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    level_label = models.CharField(max_length=200, blank=True)
    argument = models.TextField(blank=True)
    strengths = models.TextField(blank=True)
    weaknesses = models.TextField(blank=True)
    evidence_gaps = models.TextField(blank=True)
    improvement_proposals = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=0)
    review_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["requirement__position", "assessor_person_id", "id"]
        permissions = [("review_individualassessment", "Can request revisions of assessments")]
        constraints = [
            models.UniqueConstraint(
                fields=["requirement", "assessor"],
                condition=~models.Q(status="withdrawn"),
                name="quality_assessment_one_live_per_assessor",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=AssessmentStatus.values),
                name="quality_assessment_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.requirement.code} · {self.assessor_person}"

    @property
    def is_archived(self) -> bool:
        return self.process.is_archived

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        super().save(*args, **kwargs)


class AssessmentRevision(models.Model):
    """Append-only copy of each submitted version of an individual assessment."""

    assessment = models.ForeignKey(
        IndividualAssessment, on_delete=models.PROTECT, related_name="revisions"
    )
    revision = models.PositiveIntegerField()
    data = models.JSONField()
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["assessment", "revision"]
        default_permissions = ("view",)
        constraints = [
            models.UniqueConstraint(
                fields=["assessment", "revision"], name="quality_assessment_revision_unique"
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.assessment.process_id)
        if not self._state.adding:
            raise ValidationError(_("History records cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("History records cannot be deleted."))


class DeliberationStatus(models.TextChoices):
    OPEN = "open", _("Open")
    CLOSED = "closed", _("Closed")


class ConsensusKind(models.TextChoices):
    UNANIMOUS = "unanimous", _("Unanimous")
    CONSENSUS = "consensus", _("Consensus")
    MAJORITY = "majority", _("Majority (with dissent recorded)")
    NO_AGREEMENT = "no_agreement", _("No agreement (escalated)")


class Deliberation(models.Model):
    """The committee's discussion of one requirement."""

    process = models.ForeignKey(
        QualityProcess, on_delete=models.PROTECT, related_name="deliberations"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, related_name="deliberations"
    )
    committee = models.ForeignKey(
        "organization.Committee", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    status = models.CharField(
        max_length=8, choices=DeliberationStatus.choices, default=DeliberationStatus.OPEN
    )
    consensus = models.CharField(max_length=14, choices=ConsensusKind.choices, blank=True)
    conclusion = models.TextField(blank=True)
    dissent_summary = models.TextField(blank=True)
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["process", "requirement__position", "-opened_at"]
        permissions = [("close_deliberation", "Can close deliberations")]
        constraints = [
            models.UniqueConstraint(
                fields=["requirement"],
                condition=models.Q(status="open"),
                name="quality_deliberation_one_open_per_requirement",
            ),
            models.CheckConstraint(
                condition=models.Q(status="open")
                | (~models.Q(consensus="") & ~models.Q(conclusion="")),
                name="quality_deliberation_closed_has_conclusion",
            ),
            models.CheckConstraint(
                condition=~models.Q(consensus="majority") | ~models.Q(dissent_summary=""),
                name="quality_deliberation_majority_records_dissent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.requirement.code} ({self.get_status_display()})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        super().save(*args, **kwargs)


class EntryKind(models.TextChoices):
    OBSERVATION = "observation", _("Observation")
    OBJECTION = "objection", _("Objection / disagreement")
    EVIDENCE_REQUEST = "evidence_request", _("Request for additional evidence")
    PROPOSAL = "proposal", _("Proposed resolution")
    DISSENT = "dissent", _("Dissenting opinion")


class DeliberationEntry(models.Model):
    """Append-only contribution to a deliberation."""

    deliberation = models.ForeignKey(Deliberation, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField(max_length=20, choices=EntryKind.choices)
    text = models.TextField()
    proposed_value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["deliberation", "created_at", "id"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.deliberation.process_id)
        if not self._state.adding:
            raise ValidationError(_("Deliberation entries cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Deliberation entries cannot be deleted."))


class JudgmentStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    IN_REVIEW = "in_review", _("In review")
    APPROVED = "approved", _("Approved")
    SUPERSEDED = "superseded", _("Superseded by a correction")


class AcademicJudgment(models.Model):
    """The formal, justified judgment on one requirement, issued by a deciding body after
    deliberation. Approved judgments are immutable; corrections create a new version that
    supersedes the old one, with a recorded reason."""

    process = models.ForeignKey(QualityProcess, on_delete=models.PROTECT, related_name="judgments")
    requirement = models.ForeignKey(Requirement, on_delete=models.PROTECT, related_name="judgments")
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=12, choices=JudgmentStatus.choices, default=JudgmentStatus.DRAFT
    )
    deliberation = models.ForeignKey(
        Deliberation, on_delete=models.PROTECT, null=True, blank=True, related_name="judgments"
    )
    deciding_committee = models.ForeignKey(
        "organization.Committee", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    level_label = models.CharField(max_length=200, blank=True)
    scale_description = models.CharField(max_length=300, blank=True)
    justification = models.TextField(blank=True)
    strengths = models.TextField(blank=True)
    findings = models.TextField(blank=True)
    opportunities = models.TextField(blank=True)
    decided_on = models.DateField(null=True, blank=True)
    supersedes = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="superseded_by"
    )
    correction_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["process", "requirement__position", "-version"]
        permissions = [("approve_academicjudgment", "Can approve academic judgments")]
        constraints = [
            models.UniqueConstraint(
                fields=["requirement"],
                condition=models.Q(status="approved"),
                name="quality_judgment_one_approved_per_requirement",
            ),
            models.UniqueConstraint(
                fields=["requirement"],
                condition=models.Q(status__in=["draft", "in_review"]),
                name="quality_judgment_one_open_per_requirement",
            ),
            models.UniqueConstraint(
                fields=["requirement", "version"], name="quality_judgment_unique_version"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["draft"])
                | (
                    ~models.Q(justification="")
                    & (models.Q(value__isnull=False) | ~models.Q(level_label=""))
                ),
                name="quality_judgment_reviewed_needs_justification",
            ),
            models.CheckConstraint(
                condition=~models.Q(version__gt=1) | ~models.Q(correction_reason=""),
                name="quality_judgment_correction_needs_reason",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.requirement.code} v{self.version}"

    @property
    def is_archived(self) -> bool:
        return self.process.is_archived

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        if self.pk:
            stored = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            # The only change an approved judgment admits is being superseded.
            if stored == JudgmentStatus.SUPERSEDED or (
                stored == JudgmentStatus.APPROVED and self.status != JudgmentStatus.SUPERSEDED
            ):
                raise ValidationError(_("An approved judgment is immutable."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Judgments cannot be deleted."))


# --- Activities, schedule and responsibilities -----------------------------------------------


class ActivityKind(models.TextChoices):
    TASK = "task", _("Task")
    MILESTONE = "milestone", _("Milestone")
    DELIVERABLE = "deliverable", _("Deliverable")


class ActivityStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    IN_PROGRESS = "in_progress", _("In progress")
    BLOCKED = "blocked", _("Blocked")
    AWAITING_REVIEW = "awaiting_review", _("Awaiting review")
    DONE = "done", _("Done")
    CANCELLED = "cancelled", _("Cancelled")


OPEN_ACTIVITY_STATUSES = (
    ActivityStatus.PENDING,
    ActivityStatus.IN_PROGRESS,
    ActivityStatus.BLOCKED,
    ActivityStatus.AWAITING_REVIEW,
)


class ProcessActivity(models.Model):
    """Planned work of a process: tasks, subtasks, milestones and deliverables, with
    dependencies. Completing a deliverable needs an evidence version and a reviewer."""

    process = models.ForeignKey(QualityProcess, on_delete=models.PROTECT, related_name="activities")
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="subtasks"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.PROTECT, null=True, blank=True, related_name="activities"
    )
    kind = models.CharField(max_length=12, choices=ActivityKind.choices, default=ActivityKind.TASK)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    responsible = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    collaborators = models.ManyToManyField("organization.Person", blank=True, related_name="+")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    priority = models.CharField(
        max_length=8,
        choices=[("low", _("Low")), ("medium", _("Medium")), ("high", _("High"))],
        default="medium",
    )
    status = models.CharField(
        max_length=16, choices=ActivityStatus.choices, default=ActivityStatus.PENDING
    )
    progress = models.PositiveSmallIntegerField(default=0)
    depends_on = models.ManyToManyField(
        "self", symmetrical=False, blank=True, related_name="dependents"
    )
    requires_deliverable = models.BooleanField(default=False)
    deliverable_version = models.ForeignKey(
        "evidence.EvidenceVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    blocked_reason = models.TextField(blank=True)
    completion_notes = models.TextField(blank=True)
    source_reference = models.CharField(
        max_length=200,
        blank=True,
        help_text=_("Where the activity comes from (e.g. a meeting commitment)."),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["process", "due_date", "id"]
        verbose_name_plural = "process activities"
        indexes = [models.Index(fields=["status", "due_date"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(progress__lte=100), name="quality_activity_progress_range"
            ),
            models.CheckConstraint(
                condition=models.Q(due_date__isnull=True)
                | models.Q(start_date__isnull=True)
                | models.Q(due_date__gte=models.F("start_date")),
                name="quality_activity_dates_ordered",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="blocked") | ~models.Q(blocked_reason=""),
                name="quality_activity_blocked_needs_reason",
            ),
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("id")), name="quality_activity_not_own_parent"
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def is_archived(self) -> bool:
        return self.process.is_archived

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.process_id)
        super().save(*args, **kwargs)


class ActivityComment(models.Model):
    activity = models.ForeignKey(ProcessActivity, on_delete=models.PROTECT, related_name="comments")
    text = models.TextField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["activity", "created_at", "id"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_not_archived(self.activity.process_id)
        if not self._state.adding:
            raise ValidationError(_("Comments cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Comments cannot be deleted."))


# --- Retention ----------------------------------------------------------------------------------


class RetentionRule(models.Model):
    """How long the institution keeps the record of an archived process of one kind, counted from
    the archive date. The institution sets every period (there are no defaults) and states where it
    comes from. CurMan never deletes anything: it shows when the period is reached, and disposal
    is decided and carried out in the institution's records-management system."""

    kind = models.CharField(max_length=30, choices=ProcessKind.choices, unique=True)
    retention_years = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(200)]
    )
    basis = models.TextField(
        help_text=_("Where the period comes from, e.g. the institution's retention schedule.")
    )
    disposition = models.TextField(
        blank=True,
        help_text=_("What happens when the period is reached, e.g. transfer to the archive."),
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.retention_years}"
