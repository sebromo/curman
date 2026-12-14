from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from django.db.models.manager import Manager


class Role(models.Model):
    """Configurable bundle of Django permissions. Not a job title and not an org position."""

    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    permissions = models.ManyToManyField(Permission, related_name="roles", blank=True)
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ScopeType(models.TextChoices):
    INSTITUTION = "institution", _("Whole institution")
    UNIT = "unit", _("Organizational unit and its descendants")


class AssignmentQuerySet(models.QuerySet["RoleAssignment"]):
    def active(self, on: date | None = None) -> AssignmentQuerySet:
        today = on or timezone.localdate()
        return self.filter(is_active=True, start_date__lte=today).filter(
            models.Q(end_date__isnull=True) | models.Q(end_date__gte=today)
        )


class RoleAssignment(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="role_assignments"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    scope_type = models.CharField(
        max_length=20, choices=ScopeType.choices, default=ScopeType.INSTITUTION
    )
    scope_unit = models.ForeignKey(
        "organization.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects: Manager[RoleAssignment] = AssignmentQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(scope_type="institution", scope_unit__isnull=True))
                | (models.Q(scope_type="unit", scope_unit__isnull=False)),
                name="access_assignment_scope_consistent",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="access_assignment_valid_period",
            ),
        ]


class ActivationPurpose(models.TextChoices):
    ACTIVATION = "activation", _("Account activation")
    EMAIL_VERIFICATION = "email_verification", _("E-mail verification")


class DeliveryStatus(models.TextChoices):
    SENT = "sent", _("Sent")
    FAILED = "failed", _("Delivery failed")
    NOT_CONFIGURED = "not_configured", _("E-mail delivery not configured")
    MANUAL = "manual", _("Delivered by the operator")


class AccountActivation(models.Model):
    """A single-use, expiring link to activate an account or verify an e-mail address.

    Only the SHA-256 hash of the random token is stored; the token itself exists only in the
    message sent to the person. Issuing a new link revokes the earlier unused ones."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="activations"
    )
    purpose = models.CharField(max_length=20, choices=ActivationPurpose.choices)
    token_hash = models.CharField(max_length=64, unique=True)
    # The address the link was sent to (verification applies only to that address).
    email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    delivery_status = models.CharField(max_length=20, choices=DeliveryStatus.choices)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(purpose__in=ActivationPurpose.values),
                name="ac_activation_purpose_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(delivery_status__in=DeliveryStatus.values),
                name="ac_activation_delivery_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="ac_activation_expires_after_creation",
            ),
            models.CheckConstraint(
                condition=models.Q(used_at__isnull=True) | models.Q(revoked_at__isnull=True),
                name="ac_activation_used_or_revoked",
            ),
        ]

    @property
    def is_usable(self) -> bool:
        return self.used_at is None and self.revoked_at is None and self.expires_at > timezone.now()
