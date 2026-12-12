from typing import Any

from django.utils.translation import gettext as _
from rest_framework import serializers

from apps.identity.models import User

from .models import (
    Appointment,
    Committee,
    CommitteeMembership,
    OrganizationalUnit,
    Person,
    UnitReorganization,
    UnitType,
    UserPersonLink,
)


class UnitTypeSerializer(serializers.ModelSerializer[UnitType]):
    class Meta:
        model = UnitType
        fields = ["id", "code", "name", "name_en", "is_active"]


class OrganizationalUnitSerializer(serializers.ModelSerializer[OrganizationalUnit]):
    class Meta:
        model = OrganizationalUnit
        fields = [
            "id",
            "type",
            "code",
            "name",
            "name_en",
            "description",
            "parent",
            "path",
            "is_active",
            "effective_from",
            "effective_until",
        ]
        read_only_fields = ["path", "is_active"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance and "parent" in attrs and attrs["parent"] != self.instance.parent:
            raise serializers.ValidationError(
                {"parent": _("Use the reassign action to move a unit.")}
            )
        parent = attrs.get("parent")
        if parent is not None and not parent.is_active:
            raise serializers.ValidationError({"parent": _("The parent unit is inactive.")})
        return attrs


class ReassignSerializer(serializers.Serializer[None]):
    new_parent = serializers.PrimaryKeyRelatedField(
        queryset=OrganizationalUnit.objects.all(), allow_null=True
    )
    effective_date = serializers.DateField()
    reason = serializers.CharField(allow_blank=True, default="")


class UnitReorganizationSerializer(serializers.ModelSerializer[UnitReorganization]):
    class Meta:
        model = UnitReorganization
        fields = [
            "id",
            "unit",
            "old_parent",
            "new_parent",
            "effective_date",
            "reason",
            "created_at",
        ]


class PersonSerializer(serializers.ModelSerializer[Person]):
    class Meta:
        model = Person
        fields = [
            "id",
            "person_type",
            "first_name",
            "last_name",
            "institutional_code",
            "email",
            "is_active",
        ]


class AppointmentSerializer(serializers.ModelSerializer[Appointment]):
    class Meta:
        model = Appointment
        fields = ["id", "person", "unit", "position", "start_date", "end_date"]


class CommitteeSerializer(serializers.ModelSerializer[Committee]):
    class Meta:
        model = Committee
        fields = [
            "id",
            "name",
            "name_en",
            "committee_type",
            "description",
            "responsible_unit",
            "start_date",
            "end_date",
            "is_active",
        ]


class CommitteeMembershipSerializer(serializers.ModelSerializer[CommitteeMembership]):
    class Meta:
        model = CommitteeMembership
        fields = ["id", "committee", "person", "role", "responsibilities", "start_date", "end_date"]


class UserPersonLinkSerializer(serializers.ModelSerializer[UserPersonLink]):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())

    class Meta:
        model = UserPersonLink
        fields = ["id", "user", "person", "linked_by", "linked_at", "ended_at"]
        read_only_fields = ["linked_by", "linked_at", "ended_at"]
