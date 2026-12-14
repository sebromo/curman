from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.identity.models import AccountStatus, Language, User
from apps.organization import selectors as org_selectors
from apps.organization.models import OrganizationalUnit, Person, PersonType

from . import accounts, people
from .account_serializers import ActivationSummarySerializer


class PersonAccountSummarySerializer(serializers.Serializer[User]):
    """The account a person has (details are in account administration)."""

    id = serializers.IntegerField()
    username = serializers.CharField()
    status = serializers.ChoiceField(choices=AccountStatus.choices)
    is_superuser = serializers.BooleanField()
    activation = ActivationSummarySerializer(allow_null=True)

    def to_representation(self, instance: User) -> dict[str, Any]:
        activation = accounts.latest_activation(instance)
        return {
            "id": instance.pk,
            "username": instance.username,
            "status": instance.account_status,
            "is_superuser": instance.is_superuser,
            "activation": ActivationSummarySerializer(activation).data if activation else None,
        }


class PersonWithAccountSerializer(serializers.ModelSerializer[Person]):
    """A person with their current positions and, for readers allowed to see accounts, their
    account. On creation `create_account` also opens the account (username = e-mail, pending
    until activated) and e-mails the activation link; the optional `appointment_*` fields record
    a first position."""

    full_name = serializers.CharField(source="__str__", read_only=True)
    email_verified = serializers.SerializerMethodField()
    positions = serializers.SerializerMethodField()
    account = serializers.SerializerMethodField()
    create_account = serializers.BooleanField(write_only=True, required=False, default=False)
    preferred_language = serializers.ChoiceField(
        choices=Language.choices, write_only=True, required=False
    )
    appointment_unit = serializers.PrimaryKeyRelatedField(
        queryset=OrganizationalUnit.objects.all(), write_only=True, required=False, allow_null=True
    )
    appointment_position = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=200
    )
    appointment_start_date = serializers.DateField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = Person
        fields = [
            "id",
            "full_name",
            "person_type",
            "first_name",
            "last_name",
            "institutional_code",
            "email",
            "email_verified",
            "is_active",
            "positions",
            "account",
            "created_at",
            "updated_at",
            "create_account",
            "preferred_language",
            "appointment_unit",
            "appointment_position",
            "appointment_start_date",
        ]
        read_only_fields = ["is_active", "created_at", "updated_at"]

    def get_email_verified(self, obj: Person) -> bool:
        return obj.email_verified_at is not None

    def get_positions(self, obj: Person) -> list[str]:
        return org_selectors.current_positions(obj)

    @extend_schema_field(PersonAccountSummarySerializer(allow_null=True))
    def get_account(self, obj: Person) -> dict[str, Any] | None:
        if not self.context.get("show_accounts", False) or obj.user is None:
            return None
        return PersonAccountSummarySerializer(obj.user).data

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        fields["email"].validators = []  # normalized and checked (unique) in services
        if self.instance is None:
            # Required when registering a person (it identifies them and their future account).
            fields["email"] = serializers.EmailField(max_length=254)
        return fields

    def create(self, validated_data: dict[str, Any]) -> Person:
        create_account = validated_data.pop("create_account", False)
        language = validated_data.pop("preferred_language", None)
        appointment = {
            "unit": validated_data.pop("appointment_unit", None),
            "position": validated_data.pop("appointment_position", ""),
            "start_date": validated_data.pop("appointment_start_date", None),
        }
        person, _activation = people.create_person(
            data=validated_data,
            create_account=create_account,
            language=language,
            actor=self.context["request"].user,
            appointment=appointment if appointment["unit"] is not None else None,
        )
        return person

    def update(self, instance: Person, validated_data: dict[str, Any]) -> Person:
        for key in (
            "create_account",
            "preferred_language",
            "appointment_unit",
            "appointment_position",
            "appointment_start_date",
        ):
            validated_data.pop(key, None)
        return people.update_person(
            person_id=instance.pk, data=validated_data, actor=self.context["request"].user
        )


class OpenAccountSerializer(serializers.Serializer[None]):
    preferred_language = serializers.ChoiceField(choices=Language.choices, required=False)


class PersonStatusSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(required=False, allow_blank=True, default="", max_length=500)


class RegisterAccountHolderSerializer(serializers.Serializer[None]):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())
    person_type = serializers.ChoiceField(choices=PersonType.choices)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
