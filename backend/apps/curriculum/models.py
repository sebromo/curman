from typing import Any

from django.conf import settings
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from common.immutability import LockedRecordError, ensure_parent_editable


class Level(models.TextChoices):
    TECHNICAL = "technical", _("Technical")
    TECHNOLOGICAL = "technological", _("Technological")
    UNDERGRADUATE = "undergraduate", _("Undergraduate")
    SPECIALIZATION = "specialization", _("Specialization")
    MASTERS = "masters", _("Master's")
    DOCTORATE = "doctorate", _("Doctorate")


class Modality(models.TextChoices):
    ON_SITE = "on_site", _("On-site")
    VIRTUAL = "virtual", _("Virtual")
    BLENDED = "blended", _("Blended")
    DISTANCE = "distance", _("Distance")


class AcademicProgram(models.Model):
    """Academic domain entity linked to (but distinct from) its responsible organizational unit."""

    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    level = models.CharField(max_length=20, choices=Level.choices)
    modality = models.CharField(max_length=20, choices=Modality.choices)
    unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class VersionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published")
    SUPERSEDED = "superseded", _("Superseded")


class CurriculumVersion(models.Model):
    program = models.ForeignKey(AcademicProgram, on_delete=models.PROTECT, related_name="versions")
    label = models.CharField(max_length=60)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=12, choices=VersionStatus.choices, default=VersionStatus.DRAFT
    )
    effective_from = models.DateField(null=True, blank=True)
    supersedes = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="superseded_by"
    )
    published_at = models.DateTimeField(null=True, blank=True, editable=False)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
    )

    class Meta:
        ordering = ["program", "-effective_from", "label"]
        permissions = [("publish_curriculumversion", "Can publish curriculum versions")]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "label"], name="curriculum_version_unique_label"
            ),
            models.CheckConstraint(
                condition=models.Q(status="draft")
                | models.Q(published_at__isnull=False, effective_from__isnull=False),
                name="curriculum_version_published_complete",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.program.code} {self.label}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            if self.pk:
                stored = type(self).objects.select_for_update().get(pk=self.pk)
                allowed = {
                    "draft": {"draft", "published"},
                    "published": {"published", "superseded"},
                    "superseded": {"superseded"},
                }
                if self.status not in allowed[stored.status]:
                    raise LockedRecordError(_("Invalid status change."))
                if stored.status != "draft":
                    changed = [
                        f
                        for f in (
                            "label",
                            "description",
                            "effective_from",
                            "program_id",
                            "supersedes_id",
                        )
                        if getattr(self, f) != getattr(stored, f)
                    ]
                    if changed:
                        raise LockedRecordError(_("A published curriculum version is immutable."))
            super().save(*args, **kwargs)


class Course(models.Model):
    version = models.ForeignKey(CurriculumVersion, on_delete=models.PROTECT, related_name="courses")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    component = models.CharField(max_length=120, blank=True)
    term = models.PositiveSmallIntegerField(default=1)
    credits = models.PositiveSmallIntegerField(default=0)
    hours = models.PositiveSmallIntegerField(default=0)
    prerequisites = models.ManyToManyField(
        "self", symmetrical=False, blank=True, related_name="required_by"
    )
    corequisites = models.ManyToManyField(
        "self",
        symmetrical=False,
        blank=True,
        related_name="corequired_by",
        help_text=_("Courses that must be taken in the same period or earlier."),
    )

    class Meta:
        ordering = ["version", "term", "code"]
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="course_unique_code")
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_parent_editable(CurriculumVersion, self.version_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_parent_editable(CurriculumVersion, self.version_id)
        return super().delete(*args, **kwargs)


class ReviewStatus(models.TextChoices):
    OPEN = "open", _("Open")
    CLOSED = "closed", _("Closed")


class CurricularReview(models.Model):
    """Curricular surveillance: why a change was proposed, evaluated, decided and followed up."""

    program = models.ForeignKey(AcademicProgram, on_delete=models.PROTECT, related_name="reviews")
    version = models.ForeignKey(
        CurriculumVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    committee = models.ForeignKey(
        "organization.Committee", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    title = models.CharField(max_length=300)
    findings = models.TextField(blank=True)
    recommendations = models.TextField(blank=True)
    decision = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=ReviewStatus.choices, default=ReviewStatus.OPEN
    )
    opened_on = models.DateField()
    closed_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-opened_on"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(closed_on__isnull=True)
                | models.Q(closed_on__gte=models.F("opened_on")),
                name="review_valid_period",
            )
        ]

    def __str__(self) -> str:
        return self.title
