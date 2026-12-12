from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _l

from common.immutability import LockedRecordError, ensure_parent_editable


class ModelStatus(models.TextChoices):
    DRAFT = "draft", _l("Draft")
    PUBLISHED = "published", _l("Published")


class MissingPolicy(models.TextChoices):
    IGNORE = "ignore", _l("Ignore missing scores and redistribute weights")
    ZERO = "zero", _l("Treat missing scores as the scale minimum")
    ERROR = "error", _l("Reject calculation when scores are missing")


class EvaluationModel(models.Model):
    """Versioned, configurable evaluation structure. Published versions are immutable."""

    code = models.SlugField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=ModelStatus.choices, default=ModelStatus.DRAFT)
    framework_version = models.ForeignKey(
        "regulatory_framework.FrameworkVersion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    scale_min = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1"))
    scale_max = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("5"))
    decimals = models.PositiveSmallIntegerField(default=2)
    missing_policy = models.CharField(
        max_length=10, choices=MissingPolicy.choices, default=MissingPolicy.IGNORE
    )
    weight_tolerance = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal("0.01"))
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code", "-version"]
        permissions = [("publish_evaluationmodel", "Can publish evaluation models")]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="eval_model_unique_version"),
            models.CheckConstraint(
                condition=models.Q(scale_max__gt=models.F("scale_min")),
                name="eval_model_valid_scale",
            ),
            models.CheckConstraint(
                condition=models.Q(decimals__lte=6), name="eval_model_decimals_limit"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} v{self.version}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            if self.pk:
                stored = type(self).objects.select_for_update().get(pk=self.pk)
                published_now = (
                    stored.status == ModelStatus.DRAFT and self.status == ModelStatus.PUBLISHED
                )
                if stored.status == ModelStatus.PUBLISHED:
                    raise LockedRecordError(_("A published evaluation model is immutable."))
                if self.status != stored.status and not published_now:
                    raise LockedRecordError(_("Invalid status change."))
            super().save(*args, **kwargs)


class EvaluationCriterion(models.Model):
    model = models.ForeignKey(EvaluationModel, on_delete=models.PROTECT, related_name="criteria")
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    code = models.CharField(max_length=60)
    name = models.CharField(max_length=500)
    name_en = models.CharField(max_length=500, blank=True)
    weight = models.DecimalField(max_digits=7, decimal_places=4)
    position = models.PositiveIntegerField(default=0)
    framework_node = models.ForeignKey(
        "regulatory_framework.FrameworkNode",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["model", "position", "code"]
        constraints = [
            models.UniqueConstraint(fields=["model", "code"], name="eval_criterion_unique_code"),
            models.CheckConstraint(
                condition=models.Q(weight__gt=0, weight__lte=100),
                name="eval_criterion_weight_range",
            ),
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("id")), name="eval_criterion_not_own_parent"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def clean(self) -> None:
        if self.parent_id and self.parent and self.parent.model_id != self.model_id:
            raise ValidationError(_("The parent criterion belongs to a different model."))

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_parent_editable(EvaluationModel, self.model_id)
        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_parent_editable(EvaluationModel, self.model_id)
        return super().delete(*args, **kwargs)


class EvaluationStatus(models.TextChoices):
    OPEN = "open", _l("Open")
    CLOSED = "closed", _l("Closed")


class Evaluation(models.Model):
    model = models.ForeignKey(EvaluationModel, on_delete=models.PROTECT, related_name="evaluations")
    name = models.CharField(max_length=300)
    period = models.CharField(max_length=40, blank=True)
    subject_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(
        max_length=10, choices=EvaluationStatus.choices, default=EvaluationStatus.OPEN
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("close_evaluation", "Can close evaluations"),
            ("recalculate_evaluation", "Can recalculate closed evaluations"),
        ]

    def __str__(self) -> str:
        return self.name


class EvaluationScore(models.Model):
    evaluation = models.ForeignKey(Evaluation, on_delete=models.PROTECT, related_name="scores")
    criterion = models.ForeignKey(EvaluationCriterion, on_delete=models.PROTECT, related_name="+")
    value = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    applicable = models.BooleanField(default=True)
    narrative = models.TextField(blank=True)
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["evaluation", "criterion"], name="eval_score_unique")
        ]


class EvaluationResult(models.Model):
    """Immutable calculation outcome with a full snapshot of the inputs, for reproducibility."""

    evaluation = models.ForeignKey(Evaluation, on_delete=models.PROTECT, related_name="results")
    sequence = models.PositiveIntegerField()
    total = models.DecimalField(max_digits=10, decimal_places=4, null=True)
    snapshot = models.JSONField()
    is_final = models.BooleanField(default=False)
    reason = models.TextField(blank=True)
    calculated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    calculated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["evaluation", "-sequence"]
        default_permissions = ("view",)
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation", "sequence"], name="eval_result_unique_sequence"
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise LockedRecordError(_("Calculation results are immutable."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise LockedRecordError(_("Calculation results cannot be deleted."))
