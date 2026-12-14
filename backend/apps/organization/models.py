from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _


class Timestamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UnitType(Timestamped):
    """Administrator-configurable kind of organizational unit (faculty, department, office...)."""

    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class OrganizationalUnit(Timestamped):
    type = models.ForeignKey(UnitType, on_delete=models.PROTECT, related_name="units")
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    # Materialized ancestry ("/1/5/9/") makes subtree/scope checks one indexed prefix query.
    path = models.CharField(max_length=500, blank=True, editable=False, db_index=True)
    is_active = models.BooleanField(default=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["path"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(parent=models.F("id")), name="org_unit_not_own_parent"
            ),
            models.CheckConstraint(
                condition=models.Q(effective_until__isnull=True)
                | models.Q(effective_from__isnull=True)
                | models.Q(effective_until__gte=models.F("effective_from")),
                name="org_unit_valid_period",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        with transaction.atomic():
            creating = self._state.adding
            super().save(*args, **kwargs)
            if creating:
                base = self.parent.path if self.parent_id and self.parent else "/"
                self.path = f"{base}{self.pk}/"
                type(self).objects.filter(pk=self.pk).update(path=self.path)


class UnitReorganization(models.Model):
    """History of parent changes; units are reorganized, never rewritten silently."""

    unit = models.ForeignKey(OrganizationalUnit, on_delete=models.PROTECT, related_name="moves")
    old_parent = models.ForeignKey(
        OrganizationalUnit, on_delete=models.PROTECT, null=True, related_name="+"
    )
    new_parent = models.ForeignKey(
        OrganizationalUnit, on_delete=models.PROTECT, null=True, related_name="+"
    )
    effective_date = models.DateField()
    reason = models.TextField(blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_date", "-id"]
        default_permissions = ("view",)


class PersonType(models.TextChoices):
    TEACHER = "teacher", _("Teacher")
    ACADEMIC_DIRECTOR = "academic_director", _("Academic director")
    PROGRAM_COORDINATOR = "program_coordinator", _("Program coordinator")
    DEPARTMENT_DIRECTOR = "department_director", _("Department director")
    ADMINISTRATIVE = "administrative", _("Administrative staff")
    ACADEMIC_SUPPORT = "academic_support", _("Academic support staff")
    OTHER = "other", _("Other")


class Person(Timestamped):
    """The individual recognized by the institution: the authoritative record of their names,
    primary e-mail and institutional status (ADR 0003). A person may have no account; an
    account belongs to exactly one person, for good (`user`). Positions and memberships live in
    their own models."""

    person_type = models.CharField(max_length=30, choices=PersonType.choices)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    institutional_code = models.CharField(max_length=40, blank=True)
    # Primary contact e-mail, stored in lower case; also the login identifier of the account.
    email = models.EmailField(blank=True)
    # When the person proved control of `email` (activation link or verification link).
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="person",
    )

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name_plural = "people"
        constraints = [
            models.UniqueConstraint(
                fields=["institutional_code"],
                condition=~models.Q(institutional_code=""),
                name="org_person_unique_code",
            ),
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="org_person_unique_email",
            ),
            models.CheckConstraint(
                condition=models.Q(email=Lower("email")),
                name="org_person_email_lower_case",
            ),
            models.CheckConstraint(
                condition=models.Q(user__isnull=True) | ~models.Q(email=""),
                name="org_person_account_needs_email",
            ),
            models.CheckConstraint(
                condition=models.Q(email_verified_at__isnull=True) | ~models.Q(email=""),
                name="org_person_verified_email_present",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.last_name}, {self.first_name}"


class Appointment(Timestamped):
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="appointments")
    unit = models.ForeignKey(
        OrganizationalUnit, on_delete=models.PROTECT, related_name="appointments"
    )
    position = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["person", "unit", "position", "start_date"], name="org_appointment_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="org_appointment_valid_period",
            ),
        ]


class CommitteeType(models.TextChoices):
    ACADEMIC = "academic", _("Academic committee")
    CURRICULUM = "curriculum", _("Curriculum committee")
    SELF_EVALUATION = "self_evaluation", _("Self-evaluation committee")
    ACCREDITATION = "accreditation", _("Accreditation committee")
    QUALITY = "quality", _("Quality-assurance group")
    ACADEMIC_SUPPORT = "academic_support", _("Academic support group")
    WORKING_GROUP = "working_group", _("Working group")
    SPECIAL_COMMISSION = "special_commission", _("Special commission")
    OTHER = "other", _("Other")


class Committee(Timestamped):
    """Cross-functional body, modeled separately from the organizational hierarchy."""

    name = models.CharField(max_length=300)
    name_en = models.CharField(max_length=300, blank=True)
    committee_type = models.CharField(max_length=30, choices=CommitteeType.choices)
    description = models.TextField(blank=True)
    responsible_unit = models.ForeignKey(
        OrganizationalUnit, on_delete=models.PROTECT, related_name="committees"
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(start_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="org_committee_valid_period",
            )
        ]

    def __str__(self) -> str:
        return self.name


class MembershipRole(models.TextChoices):
    MEMBER = "member", _("Member")
    CHAIR = "chair", _("Chair / coordinator")
    SECRETARY = "secretary", _("Secretary")
    ADVISOR = "advisor", _("Advisor")


class CommitteeMembership(Timestamped):
    committee = models.ForeignKey(Committee, on_delete=models.PROTECT, related_name="memberships")
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="memberships")
    role = models.CharField(
        max_length=20, choices=MembershipRole.choices, default=MembershipRole.MEMBER
    )
    responsibilities = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["committee", "-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["committee", "person", "role", "start_date"], name="org_membership_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="org_membership_valid_period",
            ),
        ]


class UserPersonLink(models.Model):
    """History of the links between accounts and people before ADR 0003. Read-only: the link
    is now `Person.user` (one account per person, for good)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="person_links"
    )
    person = models.ForeignKey(Person, on_delete=models.PROTECT, related_name="user_links")
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    linked_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-linked_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(ended_at__isnull=True),
                name="org_link_one_active_per_user",
            ),
            models.UniqueConstraint(
                fields=["person"],
                condition=models.Q(ended_at__isnull=True),
                name="org_link_one_active_per_person",
            ),
        ]


class InstitutionProfile(Timestamped):
    """Institutional identity and branding. A single row (enforced by a constraint)."""

    singleton = models.BooleanField(default=True, editable=False)
    name = models.CharField(_("name"), max_length=300)
    short_name = models.CharField(_("short name"), max_length=60, blank=True)
    legal_character = models.CharField(
        _("institutional character"),
        max_length=120,
        blank=True,
        help_text=_("As stated in the official record, e.g. 'Institución Universitaria'."),
    )
    snies_code = models.CharField(_("SNIES code"), max_length=20, blank=True)
    tax_id = models.CharField(_("tax identification (NIT)"), max_length=30, blank=True)
    city = models.CharField(_("city"), max_length=120, blank=True)
    website = models.URLField(_("website"), blank=True)
    primary_color = models.CharField(_("primary color"), max_length=7, default="#2563EB")
    secondary_color = models.CharField(_("secondary color"), max_length=7, default="#64748B")
    logo = models.BinaryField(_("logo"), null=True, blank=True, editable=False)
    logo_content_type = models.CharField(max_length=40, blank=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["singleton"], name="organization_single_profile"),
            models.CheckConstraint(
                condition=models.Q(singleton=True), name="organization_profile_singleton_true"
            ),
            models.CheckConstraint(
                condition=models.Q(primary_color__regex=r"^#[0-9A-Fa-f]{6}$")
                & models.Q(secondary_color__regex=r"^#[0-9A-Fa-f]{6}$"),
                name="organization_profile_colors_hex",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AcademicPeriod(Timestamped):
    """An academic term (semester, year…) as the institution defines it. At most one current."""

    code = models.CharField(_("code"), max_length=20, unique=True)
    name = models.CharField(_("name"), max_length=120)
    kind = models.CharField(
        _("kind"), max_length=40, blank=True, help_text=_("e.g. semestre, año, trimestre")
    )
    start_date = models.DateField(_("start date"))
    end_date = models.DateField(_("end date"))
    is_current = models.BooleanField(_("current"), default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gt=models.F("start_date")),
                name="organization_period_dates_ordered",
            ),
            models.UniqueConstraint(
                fields=["is_current"],
                condition=models.Q(is_current=True),
                name="organization_single_current_period",
            ),
        ]

    def __str__(self) -> str:
        return self.code
