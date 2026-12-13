from typing import Any

from rest_framework import serializers

from apps.identity.models import User

from . import accounts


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


class AccountSerializer(serializers.ModelSerializer[User]):
    """User administration. Superuser/staff flags are operator-only and never writable here."""

    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, trim_whitespace=False
    )

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "email",
            "preferred_language",
            "is_active",
            "is_superuser",
            "has_usable_password",
            "last_login",
            "date_joined",
            "password",
        ]
        read_only_fields = ["is_active", "is_superuser", "last_login", "date_joined"]

    has_usable_password = serializers.SerializerMethodField()

    def get_has_usable_password(self, obj: User) -> bool:
        return obj.has_usable_password()

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["username"].read_only = True
        fields["username"].validators = []  # uniqueness (case-insensitive) checked in services
        return fields

    def create(self, validated_data: dict[str, Any]) -> User:
        password = validated_data.pop("password", "") or None
        return accounts.create_user(
            data=validated_data, password=password, actor=self.context["request"].user
        )

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:
        validated_data.pop("password", None)
        return accounts.update_user(
            user=instance, data=validated_data, actor=self.context["request"].user
        )
