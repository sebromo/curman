"""Committee meetings: agenda, attendance, minutes, decisions and commitments.

Approved minutes are immutable together with their decisions and commitments' content; only the
follow-up state of a commitment (progress, completion) keeps changing after approval."""

from typing import Any

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class MeetingStatus(models.TextChoices):
    SCHEDULED = "scheduled", _("Scheduled")
    HELD = "held", _("Held")
    CANCELLED = "cancelled", _("Cancelled")


class MinutesStatus(models.TextChoices):
    NONE = "none", _("Not started")
    DRAFT = "draft", _("Draft")
    APPROVED = "approved", _("Approved")


class Meeting(models.Model):
    committee = models.ForeignKey(
        "organization.Committee", on_delete=models.PROTECT, related_name="+"
    )
    process = models.ForeignKey(
        "quality_processes.QualityProcess",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    title = models.CharField(max_length=300)
    scheduled_start = models.DateTimeField()
    scheduled_end = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=MeetingStatus.choices, default=MeetingStatus.SCHEDULED
    )
    minutes = models.TextField(blank=True)
    minutes_status = models.CharField(
        max_length=10, choices=MinutesStatus.choices, default=MinutesStatus.NONE
    )
    minutes_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    minutes_approved_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-scheduled_start"]
        permissions = [("approve_minutes", "Can approve meeting minutes")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(scheduled_end__isnull=True)
                | models.Q(scheduled_end__gte=models.F("scheduled_start")),
                name="governance_meeting_times_ordered",
            ),
            models.CheckConstraint(
                condition=~models.Q(minutes_status="approved") | models.Q(status="held"),
                name="governance_minutes_only_for_held_meetings",
            ),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def is_locked(self) -> bool:
        return (
            self.minutes_status == MinutesStatus.APPROVED or self.status == MeetingStatus.CANCELLED
        )


def ensure_meeting_open(meeting_id: int) -> None:
    row = Meeting.objects.filter(pk=meeting_id).values("minutes_status", "status").first()
    if row is None:
        return
    if row["minutes_status"] == MinutesStatus.APPROVED or row["status"] == MeetingStatus.CANCELLED:
        raise ValidationError(_("The minutes are approved; the meeting record is closed."))


class AgendaItem(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="agenda")
    position = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    requirement = models.ForeignKey(
        "quality_processes.Requirement",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    presenter = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    discussion = models.TextField(blank=True)

    class Meta:
        ordering = ["meeting", "position", "id"]

    def __str__(self) -> str:
        return self.title

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_meeting_open(self.meeting_id)
        super().save(*args, **kwargs)


class AttendanceStatus(models.TextChoices):
    INVITED = "invited", _("Invited")
    PRESENT = "present", _("Present")
    ABSENT = "absent", _("Absent")
    EXCUSED = "excused", _("Excused")


class Attendance(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="attendance")
    person = models.ForeignKey("organization.Person", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=AttendanceStatus.choices, default=AttendanceStatus.INVITED
    )
    role = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ["meeting", "person__last_name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["meeting", "person"], name="governance_attendance_unique"
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_meeting_open(self.meeting_id)
        super().save(*args, **kwargs)


class DecisionKind(models.TextChoices):
    DECISION = "decision", _("Decision")
    AGREEMENT = "agreement", _("Agreement")
    RECOMMENDATION = "recommendation", _("Recommendation")


class MeetingDecision(models.Model):
    """A decision recorded in the minutes, optionally traceable to the record it concerns
    (a process, a judgment, an evidence request, an improvement action…)."""

    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="decisions")
    agenda_item = models.ForeignKey(
        AgendaItem, on_delete=models.PROTECT, null=True, blank=True, related_name="decisions"
    )
    kind = models.CharField(
        max_length=16, choices=DecisionKind.choices, default=DecisionKind.DECISION
    )
    text = models.TextField()
    votes_for = models.PositiveSmallIntegerField(null=True, blank=True)
    votes_against = models.PositiveSmallIntegerField(null=True, blank=True)
    abstentions = models.PositiveSmallIntegerField(null=True, blank=True)
    target_type = models.ForeignKey(
        ContentType, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    target_id = models.PositiveBigIntegerField(null=True, blank=True)
    target = GenericForeignKey("target_type", "target_id")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["meeting", "id"]
        indexes = [models.Index(fields=["target_type", "target_id"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(target_type__isnull=True, target_id__isnull=True)
                | models.Q(target_type__isnull=False, target_id__isnull=False),
                name="governance_decision_target_complete",
            )
        ]

    def __str__(self) -> str:
        return self.text[:80]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_meeting_open(self.meeting_id)
        super().save(*args, **kwargs)


class CommitmentStatus(models.TextChoices):
    OPEN = "open", _("Open")
    IN_PROGRESS = "in_progress", _("In progress")
    DONE = "done", _("Done")
    CANCELLED = "cancelled", _("Cancelled")


class Commitment(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="commitments")
    decision = models.ForeignKey(
        MeetingDecision, on_delete=models.PROTECT, null=True, blank=True, related_name="commitments"
    )
    description = models.TextField()
    responsible = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, related_name="+"
    )
    due_date = models.DateField()
    status = models.CharField(
        max_length=12, choices=CommitmentStatus.choices, default=CommitmentStatus.OPEN
    )
    completion_notes = models.TextField(blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    activity = models.ForeignKey(
        "quality_processes.ProcessActivity",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text=_("The process activity created to follow up the commitment."),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "id"]
        indexes = [models.Index(fields=["status", "due_date"])]

    def __str__(self) -> str:
        return self.description[:80]
