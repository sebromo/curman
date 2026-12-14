from typing import Any

from django.core.exceptions import ObjectDoesNotExist
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.identity.models import AccountStatus, ExternalIdentity, User
from apps.organization.models import Person

from . import accounts
from .models import AccountActivation, DeliveryStatus, RoleAssignment


class LoginSerializer(serializers.Serializer[None]):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class PasswordChangeSerializer(serializers.Serializer[None]):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class PasswordResetRequestSerializer(serializers.Serializer[None]):
    username = serializers.CharField(max_length=150)


class PasswordResetConfirmSerializer(serializers.Serializer[None]):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(trim_whitespace=False)


class PasswordSetSerializer(serializers.Serializer[None]):
    new_password = serializers.CharField(trim_whitespace=False)


class AuthOptionsSerializer(serializers.Serializer[None]):
    password_reset_enabled = serializers.BooleanField()
    session_idle_seconds = serializers.IntegerField()
    session_absolute_seconds = serializers.IntegerField()


class TokenSerializer(serializers.Serializer[None]):
    token = serializers.CharField(max_length=200, trim_whitespace=False)


class TokenPasswordSerializer(serializers.Serializer[None]):
    token = serializers.CharField(max_length=200, trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class StatusChangeSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


class IdentityLinkSerializer(serializers.Serializer[None]):
    provider = serializers.CharField(max_length=40)
    subject = serializers.CharField(max_length=255)


class IdentityRevokeSerializer(serializers.Serializer[None]):
    identity = serializers.IntegerField()


class ExternalIdentitySerializer(serializers.ModelSerializer[ExternalIdentity]):
    """A bound external identity. The provider's subject identifier is not exposed."""

    class Meta:
        model = ExternalIdentity
        fields = ["id", "provider", "status", "created_at", "last_login_at", "revoked_at"]


class AccountPersonSerializer(serializers.Serializer[Person]):
    id = serializers.IntegerField()
    full_name = serializers.CharField()
    email = serializers.EmailField()
    email_verified = serializers.BooleanField()
    is_active = serializers.BooleanField()

    def to_representation(self, instance: Person) -> dict[str, Any]:
        return {
            "id": instance.pk,
            "full_name": str(instance),
            "email": instance.email,
            "email_verified": instance.email_verified_at is not None,
            "is_active": instance.is_active,
        }


class AccountRoleSerializer(serializers.Serializer[RoleAssignment]):
    id = serializers.IntegerField()
    role = serializers.CharField()
    scope_type = serializers.CharField()
    scope_unit = serializers.CharField(allow_null=True)

    def to_representation(self, instance: RoleAssignment) -> dict[str, Any]:
        return {
            "id": instance.pk,
            "role": instance.role.name,
            "scope_type": instance.scope_type,
            "scope_unit": instance.scope_unit.name if instance.scope_unit else None,
        }


class ActivationSummarySerializer(serializers.Serializer[AccountActivation]):
    """The latest activation link: when it was issued, whether it was delivered, until when it
    is valid. Never the token."""

    delivery_status = serializers.ChoiceField(choices=DeliveryStatus.choices)
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()
    used = serializers.BooleanField()
    usable = serializers.BooleanField()

    def to_representation(self, instance: AccountActivation) -> dict[str, Any]:
        return {
            "delivery_status": instance.delivery_status,
            "created_at": instance.created_at,
            "expires_at": instance.expires_at,
            "used": instance.used_at is not None,
            "usable": instance.is_usable,
        }


class AccountSerializer(serializers.ModelSerializer[User]):
    """Account administration (read-only). Names and e-mail come from the person the account
    belongs to, the authoritative record; they are edited there. Superuser/staff flags are
    operator-only."""

    status = serializers.ChoiceField(
        source="account_status", choices=AccountStatus.choices, read_only=True
    )
    person = serializers.SerializerMethodField()
    identities = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    activation = serializers.SerializerMethodField()
    has_usable_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "status",
            "is_superuser",
            "has_usable_password",
            "last_login",
            "date_joined",
            "person",
            "identities",
            "roles",
            "activation",
        ]
        read_only_fields = fields

    @extend_schema_field(AccountPersonSerializer(allow_null=True))
    def get_person(self, obj: User) -> dict[str, Any] | None:
        # `Person.user` is one-to-one; the account list selects it with the account.
        try:
            person = obj.person
        except ObjectDoesNotExist:
            person = None
        return AccountPersonSerializer(person).data if person else None

    @extend_schema_field(ExternalIdentitySerializer(many=True))
    def get_identities(self, obj: User) -> list[dict[str, Any]]:
        return list(ExternalIdentitySerializer(obj.external_identities.all(), many=True).data)

    @extend_schema_field(AccountRoleSerializer(many=True))
    def get_roles(self, obj: User) -> list[dict[str, Any]]:
        assignments = getattr(obj, "active_assignments", None)
        if assignments is None:
            assignments = (
                RoleAssignment.objects.active()
                .filter(user=obj)
                .select_related("role", "scope_unit")
            )
        return [AccountRoleSerializer(a).data for a in assignments]

    @extend_schema_field(ActivationSummarySerializer(allow_null=True))
    def get_activation(self, obj: User) -> dict[str, Any] | None:
        links = getattr(obj, "activation_links", None)
        activation = (
            (links[0] if links else None) if links is not None else accounts.latest_activation(obj)
        )
        return ActivationSummarySerializer(activation).data if activation else None

    def get_has_usable_password(self, obj: User) -> bool:
        return obj.has_usable_password()
