from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _l

from common.immutability import ensure_parent_editable


class ContributionLevel(models.Model):
    """Configurable contribution scale (no institutionally mandated scale is assumed)."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    value = models.PositiveSmallIntegerField(
        help_text="Ordering/weight used in aggregation reports."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["value"]

    def __str__(self) -> str:
        return self.name


class Kind(models.TextChoices):
    RAP = "rap", _l("Program learning outcome (RAP)")
    RAA = "raa", _l("Course learning outcome (RAA)")


class LearningOutcome(models.Model):
    curriculum_version = models.ForeignKey(
        "curriculum.CurriculumVersion", on_delete=models.PROTECT, related_name="+"
    )
    kind = models.CharField(max_length=3, choices=Kind.choices)
    code = models.CharField(max_length=40)
    description = models.TextField()
    description_en = models.TextField(blank=True)
    course = models.ForeignKey(
        "curriculum.Course",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="outcomes",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["curriculum_version", "kind", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["curriculum_version", "code"], name="outcome_unique_code"
            ),
            models.CheckConstraint(
                condition=models.Q(kind="rap", course__isnull=True)
                | models.Q(kind="raa", course__isnull=False),
                name="outcome_course_only_for_raa",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code}"

    def clean(self) -> None:
        if self.course_id and self.course and self.course.version_id != self.curriculum_version_id:
            raise ValidationError(_("The course belongs to a different curriculum version."))

    def save(self, *args: Any, **kwargs: Any) -> None:
        from apps.curriculum.models import CurriculumVersion

        ensure_parent_editable(CurriculumVersion, self.curriculum_version_id)
        self.clean()
        super().save(*args, **kwargs)


class OutcomeMapping(models.Model):
    raa = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="contributes_to"
    )
    rap = models.ForeignKey(LearningOutcome, on_delete=models.PROTECT, related_name="supported_by")
    level = models.ForeignKey(ContributionLevel, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["raa", "rap"], name="mapping_unique_pair")]

    def clean(self) -> None:
        if self.raa.kind != Kind.RAA or self.rap.kind != Kind.RAP:
            raise ValidationError(
                _("A mapping links a course outcome (RAA) to a program outcome (RAP).")
            )
        if self.raa.curriculum_version_id != self.rap.curriculum_version_id:
            raise ValidationError(_("Both outcomes must belong to the same curriculum version."))

    def save(self, *args: Any, **kwargs: Any) -> None:
        from apps.curriculum.models import CurriculumVersion

        self.clean()
        ensure_parent_editable(CurriculumVersion, self.raa.curriculum_version_id)
        super().save(*args, **kwargs)


class OutcomeAssessment(models.Model):
    """Recorded achievement evidence for an outcome in a period. Never inferred automatically."""

    outcome = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="assessments"
    )
    period = models.CharField(max_length=40)
    method = models.CharField(max_length=200)
    result = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    observations = models.TextField(blank=True)
    assessed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assessed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assessed_at"]
