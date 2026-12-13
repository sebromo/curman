"""Surveys: versioned questionnaires, invitations, responses and analysis.

Integrity rules:
* a published version's structure is immutable; responses belong to the version answered;
* anonymous versions store responses with a random UUID, no respondent and only the date, and
  the API never relates an invitation to a response;
* results for groups smaller than the version's minimum group size are suppressed;
* one response per invitation (the token is consumed in the same transaction)."""

import uuid
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class Survey(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    purpose = models.TextField(blank=True)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    process = models.ForeignKey(
        "quality_processes.QualityProcess",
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
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class VersionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published (collecting)")
    CLOSED = "closed", _("Closed")


class SurveyVersion(models.Model):
    survey = models.ForeignKey(Survey, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=10, choices=VersionStatus.choices, default=VersionStatus.DRAFT
    )
    anonymous = models.BooleanField(default=True)
    target_population = models.TextField(blank=True)
    sampling_notes = models.TextField(blank=True)
    introduction = models.TextField(blank=True)
    privacy_notice = models.TextField(
        blank=True,
        help_text=_("Purpose and legal basis shown to respondents (data-protection notice)."),
    )
    opens_on = models.DateField(null=True, blank=True)
    closes_on = models.DateField(null=True, blank=True)
    min_group_size = models.PositiveSmallIntegerField(
        default=5, help_text=_("Groups with fewer responses are not reported.")
    )
    requirements = models.ManyToManyField(
        "quality_processes.Requirement", blank=True, related_name="+"
    )
    indicators = models.ManyToManyField(
        "indicators.IndicatorDefinition", blank=True, related_name="+"
    )
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["survey", "-number"]
        permissions = [
            ("publish_surveyversion", "Can publish and close surveys"),
            ("view_identified_responses", "Can see who answered identified surveys"),
            ("export_responses", "Can export survey responses"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["survey", "number"], name="survey_version_unique"),
            models.CheckConstraint(
                condition=models.Q(closes_on__isnull=True)
                | models.Q(opens_on__isnull=True)
                | models.Q(closes_on__gte=models.F("opens_on")),
                name="survey_version_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(min_group_size__gte=1), name="survey_min_group_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.survey.code} v{self.number}"


def ensure_version_draft(version_id: int) -> None:
    status = SurveyVersion.objects.filter(pk=version_id).values_list("status", flat=True).first()
    if status is not None and status != VersionStatus.DRAFT:
        raise ValidationError(_("A published survey cannot change; create a new version."))


class Section(models.Model):
    version = models.ForeignKey(SurveyVersion, on_delete=models.PROTECT, related_name="sections")
    position = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["version", "position", "id"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_version_draft(self.version_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_version_draft(self.version_id)
        return super().delete(*args, **kwargs)


class QuestionKind(models.TextChoices):
    SINGLE = "single_choice", _("Single choice")
    MULTIPLE = "multiple_choice", _("Multiple choice")
    SCALE = "scale", _("Rating scale")
    NUMBER = "number", _("Number")
    TEXT = "text", _("Open text")
    DATE = "date", _("Date")


CHOICE_KINDS = (QuestionKind.SINGLE, QuestionKind.MULTIPLE, QuestionKind.SCALE)


class Question(models.Model):
    version = models.ForeignKey(SurveyVersion, on_delete=models.PROTECT, related_name="questions")
    section = models.ForeignKey(
        Section, on_delete=models.PROTECT, null=True, blank=True, related_name="questions"
    )
    code = models.SlugField(max_length=60)
    position = models.PositiveIntegerField(default=0)
    text = models.TextField()
    help_text = models.TextField(blank=True)
    kind = models.CharField(max_length=16, choices=QuestionKind.choices)
    required = models.BooleanField(default=True)
    min_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    max_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    max_length = models.PositiveIntegerField(null=True, blank=True)
    show_if_question = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    show_if_values = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["version", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="survey_question_unique_code"),
            models.CheckConstraint(
                condition=models.Q(max_value__isnull=True)
                | models.Q(min_value__isnull=True)
                | models.Q(max_value__gte=models.F("min_value")),
                name="survey_question_range_ordered",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code}: {self.text[:60]}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_version_draft(self.version_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_version_draft(self.version_id)
        return super().delete(*args, **kwargs)


class Option(models.Model):
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="options")
    value = models.CharField(max_length=60)
    label = models.CharField(max_length=300)
    numeric_value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["question", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["question", "value"], name="survey_option_unique")
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        version_id = Question.objects.values_list("version_id", flat=True).get(pk=self.question_id)
        ensure_version_draft(version_id)
        super().save(*args, **kwargs)


class InvitationStatus(models.TextChoices):
    PENDING = "pending", _("Not sent")
    SENT = "sent", _("Sent")
    USED = "used", _("Answered")
    REVOKED = "revoked", _("Revoked")


class Invitation(models.Model):
    """Eligibility to answer once. Only a hash of the access token is stored."""

    version = models.ForeignKey(SurveyVersion, on_delete=models.PROTECT, related_name="invitations")
    person = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    email = models.EmailField(blank=True)
    group = models.CharField(
        max_length=100, blank=True, help_text=_("Population group used for comparisons.")
    )
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(
        max_length=8, choices=InvitationStatus.choices, default=InvitationStatus.PENDING
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    reminders_sent = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["version", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["version", "person"],
                condition=models.Q(person__isnull=False),
                name="survey_invitation_one_per_person",
            ),
            models.CheckConstraint(
                condition=models.Q(person__isnull=False) | ~models.Q(email=""),
                name="survey_invitation_has_recipient",
            ),
        ]


class Response(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(SurveyVersion, on_delete=models.PROTECT, related_name="responses")
    group = models.CharField(max_length=100, blank=True)
    respondent = models.ForeignKey(
        "organization.Person", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    submitted_on = models.DateField()

    class Meta:
        # Ordering by the random key: storage order must not reveal submission order.
        ordering = ["version", "id"]
        default_permissions = ("view",)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValidationError(_("Responses cannot be modified."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("Responses cannot be deleted."))


class Answer(models.Model):
    response = models.ForeignKey(Response, on_delete=models.PROTECT, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="answers")
    text = models.TextField(blank=True)
    number = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    date_value = models.DateField(null=True, blank=True)
    choices = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["response", "question__position"]
        default_permissions = ("view",)
        constraints = [
            models.UniqueConstraint(fields=["response", "question"], name="survey_answer_unique")
        ]
