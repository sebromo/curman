from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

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


class Scope(models.TextChoices):
    PROGRAM = "program", _("Program learning outcome")
    COURSE = "course", _("Course learning outcome")


class LearningOutcome(models.Model):
    curriculum_version = models.ForeignKey(
        "curriculum.CurriculumVersion", on_delete=models.PROTECT, related_name="+"
    )
    scope = models.CharField(max_length=10, choices=Scope.choices)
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
    target = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_(
            "Expected achievement on the same scale as assessment results; set by the program."
        ),
    )

    class Meta:
        ordering = ["curriculum_version", "scope", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["curriculum_version", "code"], name="outcome_unique_code"
            ),
            models.CheckConstraint(
                condition=models.Q(scope="program", course__isnull=True)
                | models.Q(scope="course", course__isnull=False),
                name="outcome_course_only_for_course_scope",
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
    """Contribution of a course learning outcome to a program learning outcome."""

    course_outcome = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="contributes_to"
    )
    program_outcome = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="supported_by"
    )
    level = models.ForeignKey(ContributionLevel, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["course_outcome", "program_outcome"], name="mapping_unique_pair"
            )
        ]

    def clean(self) -> None:
        if self.course_outcome.scope != Scope.COURSE or self.program_outcome.scope != Scope.PROGRAM:
            raise ValidationError(
                _("A mapping links a course learning outcome to a program learning outcome.")
            )
        if self.course_outcome.curriculum_version_id != self.program_outcome.curriculum_version_id:
            raise ValidationError(_("Both outcomes must belong to the same curriculum version."))

    def save(self, *args: Any, **kwargs: Any) -> None:
        from apps.curriculum.models import CurriculumVersion

        self.clean()
        ensure_parent_editable(CurriculumVersion, self.course_outcome.curriculum_version_id)
        super().save(*args, **kwargs)


class OutcomeAssessment(models.Model):
    """Recorded achievement evidence for an outcome in a period. Never inferred automatically."""

    outcome = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="assessments"
    )
    period = models.CharField(max_length=40)
    method = models.CharField(max_length=200)
    result = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    students_assessed = models.PositiveIntegerField(null=True, blank=True)
    students_achieved = models.PositiveIntegerField(null=True, blank=True)
    observations = models.TextField(blank=True)
    assessed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assessed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assessed_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(students_achieved__isnull=True)
                | models.Q(students_assessed__isnull=False)
                & models.Q(students_achieved__lte=models.F("students_assessed")),
                name="assessment_achieved_within_assessed",
            ),
            models.CheckConstraint(
                condition=models.Q(result__isnull=True) | models.Q(result__gte=0),
                name="assessment_result_not_negative",
            ),
        ]


class OutcomeAlignment(models.Model):
    """Declared relation between an outcome and a regulatory framework node (e.g. a
    characteristic of an accreditation model). Part of the curriculum design: editable only
    while the version is a draft.
    """

    outcome = models.ForeignKey(
        LearningOutcome, on_delete=models.PROTECT, related_name="alignments"
    )
    framework_node = models.ForeignKey(
        "regulatory_framework.FrameworkNode", on_delete=models.PROTECT, related_name="+"
    )
    rationale = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["outcome", "framework_node"], name="outcome_alignment_unique"
            )
        ]

    def save(self, *args: Any, **kwargs: Any) -> None:
        from apps.curriculum.models import CurriculumVersion

        ensure_parent_editable(CurriculumVersion, self.outcome.curriculum_version_id)
        super().save(*args, **kwargs)


# --- Course structure: learning units, performance indicators and learning content ------------
#
# Hierarchy: a course has learning units; a unit contains its performance indicators.
# Associations (many-to-many, same course only): course outcomes <-> units, indicators <->
# learning content, assessment criteria <-> indicators. Every record here is part of the
# curriculum design, so it can only change while the course's curriculum version is a draft.


def _ensure_course_editable(course_id: int | None) -> None:
    if course_id is None:
        return
    from apps.curriculum.models import Course, CurriculumVersion

    version_id = Course.objects.filter(pk=course_id).values_list("version_id", flat=True).first()
    ensure_parent_editable(CurriculumVersion, version_id)


class CourseDesignRecord(models.Model):
    """Base of records that belong to one course and follow its curriculum version's lock."""

    class Meta:
        abstract = True

    def design_course_id(self) -> int | None:
        raise NotImplementedError

    def save(self, *args: Any, **kwargs: Any) -> None:
        _ensure_course_editable(self.design_course_id())
        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        _ensure_course_editable(self.design_course_id())
        return super().delete(*args, **kwargs)


class LearningUnit(CourseDesignRecord):
    course = models.ForeignKey(
        "curriculum.Course", on_delete=models.PROTECT, related_name="learning_units"
    )
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    outcomes = models.ManyToManyField(
        LearningOutcome,
        blank=True,
        related_name="learning_units",
        help_text=_("Course learning outcomes this unit develops."),
    )

    class Meta:
        ordering = ["course", "position", "code"]
        constraints = [
            models.UniqueConstraint(fields=["course", "code"], name="learning_unit_unique_code")
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def design_course_id(self) -> int | None:
        return self.course_id


class Dimension(models.TextChoices):
    KNOWLEDGE = "knowledge", _("Knowledge")
    SKILLS = "skills", _("Skills")
    ATTITUDES = "attitudes", _("Attitudes")
    RESPONSIBILITY = "responsibility", _("Responsibility")
    AUTONOMY = "autonomy", _("Autonomy")


class LearningContent(CourseDesignRecord):
    """A content item of a course. Classified by an optional dimension, which is not a level."""

    course = models.ForeignKey(
        "curriculum.Course", on_delete=models.PROTECT, related_name="learning_content"
    )
    title = models.CharField(max_length=300)
    title_en = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    dimension = models.CharField(max_length=20, choices=Dimension.choices, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["course", "position", "title"]

    def __str__(self) -> str:
        return self.title

    def design_course_id(self) -> int | None:
        return self.course_id


class PerformanceIndicator(CourseDesignRecord):
    """Observable evidence of performance within a learning unit (not a quality indicator)."""

    unit = models.ForeignKey(LearningUnit, on_delete=models.CASCADE, related_name="indicators")
    code = models.CharField(max_length=40)
    statement = models.TextField()
    statement_en = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    contents = models.ManyToManyField(
        LearningContent,
        blank=True,
        related_name="indicators",
        help_text=_("Learning content that supports this indicator."),
    )

    class Meta:
        ordering = ["unit", "position", "code"]
        constraints = [
            models.UniqueConstraint(fields=["unit", "code"], name="indicator_unique_code")
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.statement[:60]}"

    def design_course_id(self) -> int | None:
        return (
            LearningUnit.objects.filter(pk=self.unit_id).values_list("course_id", flat=True).first()
        )


# --- Assessment: methods, mastery scales, instruments, criteria and rubric descriptors --------


class AssessmentMethod(models.Model):
    """Institution-wide catalog of the procedures used to collect evidence of learning."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class MasteryScale(models.Model):
    """Institution-wide scale of mastery levels. No universal scale is assumed."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    name_en = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class MasteryLevel(models.Model):
    scale = models.ForeignKey(MasteryScale, on_delete=models.PROTECT, related_name="levels")
    name = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField()
    value = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["scale", "order"]
        constraints = [
            models.UniqueConstraint(fields=["scale", "order"], name="mastery_level_unique_order")
        ]

    def __str__(self) -> str:
        return f"{self.scale.name}: {self.name}"


class InstrumentType(models.TextChoices):
    RUBRIC = "rubric", _("Rubric")
    TEST = "test", _("Test")
    CHECKLIST = "checklist", _("Checklist")
    OBSERVATION_GUIDE = "observation_guide", _("Observation guide")
    OTHER = "other", _("Other")


class AssessmentInstrument(CourseDesignRecord):
    """Tool used in a course to evaluate learning (a rubric, a test, a checklist...)."""

    course = models.ForeignKey(
        "curriculum.Course", on_delete=models.PROTECT, related_name="assessment_instruments"
    )
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    instrument_type = models.CharField(max_length=20, choices=InstrumentType.choices)
    method = models.ForeignKey(
        AssessmentMethod, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    scale = models.ForeignKey(
        MasteryScale, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    description = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["course", "position", "name"]

    def __str__(self) -> str:
        return self.name

    def design_course_id(self) -> int | None:
        return self.course_id

    def clean(self) -> None:
        if self.pk:
            stored = (
                type(self).objects.filter(pk=self.pk).values_list("scale_id", flat=True).first()
            )
            if (
                stored != self.scale_id
                and CriterionDescriptor.objects.filter(criterion__instrument=self).exists()
            ):
                raise ValidationError(
                    {"scale": _("The scale cannot change while criteria have level descriptors.")}
                )


class AssessmentCriterion(CourseDesignRecord):
    """What an instrument examines; linked to the performance indicators it assesses."""

    instrument = models.ForeignKey(
        AssessmentInstrument, on_delete=models.CASCADE, related_name="criteria"
    )
    statement = models.TextField()
    statement_en = models.TextField(blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    indicators = models.ManyToManyField(
        PerformanceIndicator,
        blank=True,
        related_name="criteria",
        help_text=_("Performance indicators this criterion examines."),
    )

    class Meta:
        ordering = ["instrument", "position", "pk"]
        verbose_name_plural = "assessment criteria"

    def __str__(self) -> str:
        return self.statement[:80]

    def design_course_id(self) -> int | None:
        return (
            AssessmentInstrument.objects.filter(pk=self.instrument_id)
            .values_list("course_id", flat=True)
            .first()
        )


class CriterionDescriptor(CourseDesignRecord):
    """Expected performance for a criterion at one mastery level: a cell of a rubric."""

    criterion = models.ForeignKey(
        AssessmentCriterion, on_delete=models.CASCADE, related_name="descriptors"
    )
    level = models.ForeignKey(MasteryLevel, on_delete=models.PROTECT, related_name="+")
    description = models.TextField()
    description_en = models.TextField(blank=True)

    class Meta:
        ordering = ["criterion", "level__order"]
        constraints = [
            models.UniqueConstraint(
                fields=["criterion", "level"], name="criterion_descriptor_unique_level"
            )
        ]

    def design_course_id(self) -> int | None:
        return (
            AssessmentCriterion.objects.filter(pk=self.criterion_id)
            .values_list("instrument__course_id", flat=True)
            .first()
        )

    def clean(self) -> None:
        scale_id = (
            AssessmentCriterion.objects.filter(pk=self.criterion_id)
            .values_list("instrument__scale_id", flat=True)
            .first()
        )
        if scale_id is None:
            raise ValidationError(_("Choose a mastery scale for the instrument first."))
        level_scale = (
            MasteryLevel.objects.filter(pk=self.level_id).values_list("scale_id", flat=True).first()
        )
        if level_scale != scale_id:
            raise ValidationError(
                {"level": _("The level must belong to the instrument's mastery scale.")}
            )


def validate_same_course(course_id: int | None, related: list[Any], field: str) -> None:
    """Associations only link records of the same course."""
    for item in related:
        other = item.unit.course_id if isinstance(item, PerformanceIndicator) else item.course_id
        if other != course_id:
            raise ValidationError({field: _("Linked records must belong to the same course.")})
        if isinstance(item, LearningOutcome) and item.scope != Scope.COURSE:
            raise ValidationError({field: _("Only course learning outcomes can be linked.")})
