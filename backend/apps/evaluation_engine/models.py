from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DecimalRangeField, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from common.immutability import LockedRecordError, ensure_parent_editable


class ModelStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published")


class MissingPolicy(models.TextChoices):
    IGNORE = "ignore", _("Ignore missing scores and redistribute weights")
    ZERO = "zero", _("Treat missing scores as the scale minimum")
    ERROR = "error", _("Reject calculation when scores are missing")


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


class ScaleLevel(models.Model):
    """Optional discrete level of a model's rating scale (e.g. 1 to 5 with descriptors).

    When a model defines levels, scores must be one of their values. The descriptors are
    institutional data: nothing in the code assumes how many levels exist or what they mean.
    """

    model = models.ForeignKey(EvaluationModel, on_delete=models.PROTECT, related_name="levels")
    value = models.DecimalField(max_digits=8, decimal_places=2)
    label = models.CharField(max_length=200)
    label_en = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["model", "value"]
        constraints = [
            models.UniqueConstraint(fields=["model", "value"], name="eval_level_unique_value")
        ]

    def __str__(self) -> str:
        return f"{self.value} {self.label}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_parent_editable(EvaluationModel, self.model_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_parent_editable(EvaluationModel, self.model_id)
        return super().delete(*args, **kwargs)


class ResultBand(models.Model):
    """Qualitative interpretation of a total (e.g. "se cumple plenamente"), configured per model.

    Bands are inclusive ranges on the model's scale and must not overlap. Their wording and cut
    points are an institutional/regulatory decision recorded as data, never hardcoded.
    """

    model = models.ForeignKey(EvaluationModel, on_delete=models.PROTECT, related_name="bands")
    code = models.SlugField(max_length=40)
    label = models.CharField(max_length=200)
    label_en = models.CharField(max_length=200, blank=True)
    min_value = models.DecimalField(max_digits=8, decimal_places=4)
    max_value = models.DecimalField(max_digits=8, decimal_places=4)

    class Meta:
        ordering = ["model", "min_value"]
        constraints = [
            models.UniqueConstraint(fields=["model", "code"], name="eval_band_unique_code"),
            models.CheckConstraint(
                condition=models.Q(max_value__gte=models.F("min_value")),
                name="eval_band_ordered",
            ),
            # Bands of one model never overlap; both ends are inclusive.
            ExclusionConstraint(
                name="eval_band_no_overlap",
                expressions=[
                    ("model", RangeOperators.EQUAL),
                    (
                        models.Func(
                            "min_value",
                            "max_value",
                            models.Value("[]"),
                            function="numrange",
                            output_field=DecimalRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                violation_error_message=_("This band overlaps another band of the same model."),
            ),
        ]

    def __str__(self) -> str:
        return self.label

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_parent_editable(EvaluationModel, self.model_id)
        # Reports an overlap as a validation error before the database refuses the row.
        self.validate_constraints()
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_parent_editable(EvaluationModel, self.model_id)
        return super().delete(*args, **kwargs)


class EvaluationStatus(models.TextChoices):
    OPEN = "open", _("Open")
    CLOSED = "closed", _("Closed")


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
            ("assign_evaluator", "Can assign evaluators"),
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


class EvaluatorAssignment(models.Model):
    """Who may score an evaluation. Without criterion, the assignment covers every criterion;
    with one, it covers that criterion and its descendants. Once an evaluation has any active
    assignment, only assigned evaluators can record scores. Assignments are deactivated, never
    deleted, so the record of who was responsible survives.
    """

    evaluation = models.ForeignKey(Evaluation, on_delete=models.PROTECT, related_name="assignments")
    evaluator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    criterion = models.ForeignKey(
        EvaluationCriterion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["evaluation", "assigned_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["evaluation", "evaluator", "criterion"],
                condition=models.Q(is_active=True),
                nulls_distinct=False,
                name="eval_assignment_unique_active",
            )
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
