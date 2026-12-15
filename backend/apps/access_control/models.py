from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models.functions import Coalesce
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
            # A person holds a role in a scope at most once at any date: active assignments of
            # the same user, role and scope (0 = whole institution) never have overlapping
            # periods. Both dates are inclusive; no end date means open-ended.
            ExclusionConstraint(
                name="access_assignment_no_overlap",
                expressions=[
                    ("user", RangeOperators.EQUAL),
                    ("role", RangeOperators.EQUAL),
                    (Coalesce("scope_unit", models.Value(0)), RangeOperators.EQUAL),
                    (
                        models.Func(
                            "start_date",
                            "end_date",
                            models.Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=models.Q(is_active=True),
                violation_error_message=_(
                    "The user already holds this role in this scope for part of that period."
                ),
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


class TokenAuthMethod(models.TextChoices):
    BASIC = "client_secret_basic", _("Client secret in the Authorization header")
    POST = "client_secret_post", _("Client secret in the request body")


class IdentityProvider(models.Model):
    """An OpenID Connect provider configured by the operator in Administration > Authentication
    (ADR 0005). Providers set by CURMAN_OIDC_* environment variables are not stored here.

    The client secret is stored only encrypted (`secret_store`) and is never returned. A provider
    may be enabled only after a successful discovery test of its current settings
    (`validated_at`); changing the issuer, discovery URL, client ID or secret clears it. The code
    is fixed: bound identities and the callback URI registered at the provider refer to it."""

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    enabled = models.BooleanField(default=False)
    issuer = models.URLField(max_length=500)
    # Empty: <issuer>/.well-known/openid-configuration.
    discovery_url = models.URLField(max_length=500, blank=True)
    client_id = models.CharField(max_length=255)
    client_secret_encrypted = models.TextField(blank=True)
    secret_set_at = models.DateTimeField(null=True, blank=True)
    token_auth_method = models.CharField(
        max_length=30, choices=TokenAuthMethod.choices, default=TokenAuthMethod.BASIC
    )
    scopes = models.CharField(max_length=500, default="openid email profile")
    # Empty: the client ID.
    audience = models.CharField(max_length=255, blank=True)
    allowed_domains = models.JSONField(default=list, blank=True)
    allow_superuser = models.BooleanField(default=False)
    validated_at = models.DateTimeField(null=True, blank=True)
    sign_in_tested_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(code__regex=r"^[a-z0-9][a-z0-9-]{0,39}$"),
                name="ac_idp_code_format",
            ),
            models.CheckConstraint(
                condition=models.Q(token_auth_method__in=TokenAuthMethod.values),
                name="ac_idp_token_auth_method_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(enabled=False)
                | (models.Q(validated_at__isnull=False) & ~models.Q(client_secret_encrypted="")),
                name="ac_idp_enabled_needs_validation_and_secret",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    @property
    def effective_discovery_url(self) -> str:
        return self.discovery_url or f"{self.issuer}/.well-known/openid-configuration"


class ProviderCheckKind(models.TextChoices):
    DISCOVERY = "discovery", _("Discovery and connectivity test")
    SIGN_IN = "sign_in", _("Test sign-in")


class ProviderCheck(models.Model):
    """The outcome of one provider test, kept as history. Identified by the provider code so
    tests of environment-configured providers are kept too. `results` holds only the names and
    outcomes of the checks, never tokens, claims or secrets."""

    provider_code = models.CharField(max_length=40, db_index=True)
    kind = models.CharField(max_length=20, choices=ProviderCheckKind.choices)
    ok = models.BooleanField()
    results = models.JSONField(default=list)
    run_at = models.DateTimeField(auto_now_add=True)
    run_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-run_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind__in=ProviderCheckKind.values),
                name="ac_provider_check_kind_valid",
            ),
        ]
