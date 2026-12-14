from typing import Any

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class Language(models.TextChoices):
    SPANISH = "es", "Español"
    ENGLISH = "en", "English"


class AccountStatus(models.TextChoices):
    """Lifecycle of an account. Only `active` accounts can sign in (see ADR 0003)."""

    PENDING = "pending", _("Pending")
    ACTIVE = "active", _("Active")
    SUSPENDED = "suspended", _("Suspended")
    DEACTIVATED = "deactivated", _("Deactivated")


class User(AbstractUser):
    """Authentication account. It is deliberately not an institutional person record: the
    person it belongs to is `organization.Person.user`, and every non-superuser account has
    one (enforced at commit by a database trigger)."""

    preferred_language = models.CharField(
        _("preferred language"),
        max_length=5,
        choices=Language.choices,
        default=Language.SPANISH,
    )
    account_status = models.CharField(
        _("account status"),
        max_length=12,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
    )

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(preferred_language__in=Language.values),
                name="identity_user_preferred_language_supported",
            ),
            models.CheckConstraint(
                condition=models.Q(account_status__in=AccountStatus.values),
                name="identity_user_account_status_valid",
            ),
            # `is_active` (used by Django for authentication, sessions and permissions) is
            # derived from the status, never set independently.
            models.CheckConstraint(
                condition=models.Q(is_active=True, account_status=AccountStatus.ACTIVE)
                | (models.Q(is_active=False) & ~models.Q(account_status=AccountStatus.ACTIVE)),
                name="identity_user_is_active_matches_status",
            ),
        ]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._loaded_state = (self.account_status, self.is_active)

    def sync_is_active(self) -> None:
        """Keeps Django's flag and the status consistent. The status decides when it was
        changed; code that only knows the flag (`is_active = False`, `create_user(is_active=
        False)`) deactivates or reactivates the account."""
        loaded_status, loaded_active = self._loaded_state
        if (self.account_status == loaded_status and self.is_active != loaded_active) or (
            self._state.adding and self.account_status == AccountStatus.ACTIVE
        ):
            self.account_status = (
                AccountStatus.ACTIVE if self.is_active else AccountStatus.DEACTIVATED
            )
        self.is_active = self.account_status == AccountStatus.ACTIVE
        self._loaded_state = (self.account_status, self.is_active)

    def full_clean(self, *args: Any, **kwargs: Any) -> None:
        self.sync_is_active()
        super().full_clean(*args, **kwargs)

    def save(self, *args: object, **kwargs: object) -> None:
        self.sync_is_active()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            fields = set(update_fields)  # type: ignore[call-overload]
            if fields & {"is_active", "account_status"}:
                fields |= {"is_active", "account_status"}
            kwargs["update_fields"] = fields
        super().save(*args, **kwargs)  # type: ignore[arg-type]


class ExternalIdentityStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    REVOKED = "revoked", _("Revoked")


class ExternalIdentity(models.Model):
    """An identity at an external OpenID Connect provider bound to an account.

    `(issuer, subject)` is the provider's stable identifier of the person and the only key used
    to find the account at sign-in; e-mail plays no part. A revoked binding keeps its row so the
    pair cannot silently be bound to another account."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="external_identities"
    )
    provider = models.CharField(_("provider"), max_length=40)
    issuer = models.CharField(_("issuer"), max_length=500)
    subject = models.CharField(_("subject"), max_length=255)
    status = models.CharField(
        max_length=10, choices=ExternalIdentityStatus.choices, default=ExternalIdentityStatus.ACTIVE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    linked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    last_login_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["provider", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["issuer", "subject"], name="identity_external_identity_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=ExternalIdentityStatus.values),
                name="identity_external_identity_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(issuer="") & ~models.Q(subject=""),
                name="identity_external_identity_key_present",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider}: {self.subject}"
