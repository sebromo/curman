from typing import Any

from django.contrib.auth.models import Permission
from rest_framework import serializers

from apps.identity.serializers import UserSerializer
from apps.module_registry.definitions import DEFINITIONS
from apps.module_registry.urls import ModuleSerializer

from .models import Role, RoleAssignment
from .services import save_role

APP_LABELS = {d.code for d in DEFINITIONS}


def permissions_for(codes: list[str]) -> list[Permission]:
    found: list[Permission] = []
    for code in codes:
        app, _sep, codename = code.partition(".")
        perm = Permission.objects.filter(content_type__app_label=app, codename=codename).first()
        if app not in APP_LABELS or perm is None:
            raise serializers.ValidationError({"permission_codes": [f"Unknown permission: {code}"]})
        found.append(perm)
    return found


class RoleSerializer(serializers.ModelSerializer[Role]):
    permission_codes = serializers.ListField(
        child=serializers.CharField(), write_only=True, required=False
    )

    class Meta:
        model = Role
        fields = ["id", "code", "name", "name_en", "description", "is_system", "permission_codes"]
        read_only_fields = ["is_system"]

    def to_representation(self, instance: Role) -> dict[str, Any]:
        data: dict[str, Any] = super().to_representation(instance)
        data["permissions"] = sorted(
            f"{p.content_type.app_label}.{p.codename}"
            for p in instance.permissions.select_related("content_type")
        )
        return data

    def create(self, validated_data: dict[str, Any]) -> Role:
        codes = validated_data.pop("permission_codes", [])
        return save_role(
            role=None,
            data=validated_data,
            permissions=permissions_for(codes),
            actor=self.context["request"].user,
        )

    def update(self, instance: Role, validated_data: dict[str, Any]) -> Role:
        codes = validated_data.pop("permission_codes", None)
        perms = (
            permissions_for(codes)
            if codes is not None
            else list(instance.permissions.select_related("content_type"))
        )
        return save_role(
            role=instance,
            data=validated_data,
            permissions=perms,
            actor=self.context["request"].user,
        )


class RoleAssignmentSerializer(serializers.ModelSerializer[RoleAssignment]):
    class Meta:
        model = RoleAssignment
        fields = [
            "id",
            "user",
            "role",
            "scope_type",
            "scope_unit",
            "start_date",
            "end_date",
            "is_active",
            "assigned_by",
            "created_at",
        ]
        read_only_fields = ["scope_type", "is_active", "assigned_by", "created_at"]


class ContextSerializer(serializers.Serializer[None]):
    user = UserSerializer()
    is_superuser = serializers.BooleanField()
    permissions = serializers.ListField(child=serializers.CharField())
    modules = ModuleSerializer(many=True)
