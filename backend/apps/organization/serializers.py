from typing import Any

from django.db import models
from django.utils.translation import gettext as _
from rest_framework import serializers

from apps.identity.models import User

from .models import (
    AcademicPeriod,
    Appointment,
    Committee,
    CommitteeMembership,
    InstitutionProfile,
    OrganizationalUnit,
    Person,
    UnitReorganization,
    UnitType,
    UserPersonLink,
)
from .services import normalize_website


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
        unit_type = attrs.get("type")
        if (
            unit_type is not None
            and not unit_type.is_active
            and (self.instance is None or unit_type.pk != self.instance.type_id)
        ):
            raise serializers.ValidationError({"type": _("Select an active unit type.")})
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


class UnitTreeNodeSerializer(serializers.Serializer[None]):
    """A unit in the nested tree returned by ``units/tree/``; ``type`` is the unit type code."""

    id = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()
    type = serializers.CharField()
    is_active = serializers.BooleanField()

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        fields["children"] = UnitTreeNodeSerializer(many=True)
        return fields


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
    full_name = serializers.CharField(source="__str__", read_only=True)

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
            "is_active",
        ]


class AppointmentSerializer(serializers.ModelSerializer[Appointment]):
    person_label = serializers.CharField(source="person", read_only=True)
    unit_label = serializers.CharField(source="unit", read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id",
            "person",
            "person_label",
            "unit",
            "unit_label",
            "position",
            "start_date",
            "end_date",
        ]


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
    committee_label = serializers.CharField(source="committee", read_only=True)
    person_label = serializers.CharField(source="person", read_only=True)

    class Meta:
        model = CommitteeMembership
        fields = [
            "id",
            "committee",
            "committee_label",
            "person",
            "person_label",
            "role",
            "responsibilities",
            "start_date",
            "end_date",
        ]


class UserPersonLinkSerializer(serializers.ModelSerializer[UserPersonLink]):
    user = serializers.PrimaryKeyRelatedField(queryset=User.objects.all())

    class Meta:
        model = UserPersonLink
        fields = ["id", "user", "person", "linked_by", "linked_at", "ended_at"]
        read_only_fields = ["linked_by", "linked_at", "ended_at"]


class WebsiteField(serializers.URLField):
    """URL field that assumes https:// when the scheme is omitted."""

    def to_internal_value(self, data: Any) -> str:
        return super().to_internal_value(normalize_website(str(data)))


class InstitutionProfileSerializer(serializers.ModelSerializer[InstitutionProfile]):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.URLField: WebsiteField,
    }
    has_logo = serializers.SerializerMethodField()

    class Meta:
        model = InstitutionProfile
        fields = [
            "name",
            "short_name",
            "legal_character",
            "snies_code",
            "tax_id",
            "city",
            "website",
            "primary_color",
            "secondary_color",
            "has_logo",
            "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def get_has_logo(self, obj: InstitutionProfile) -> bool:
        return bool(obj.logo_content_type)


class LogoUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField()


class AcademicPeriodSerializer(serializers.ModelSerializer[AcademicPeriod]):
    class Meta:
        model = AcademicPeriod
        fields = ["id", "code", "name", "kind", "start_date", "end_date", "is_current", "is_active"]
        read_only_fields = ["is_current"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end <= start:
            raise serializers.ValidationError(
                {"end_date": _("The end date must be after the start date.")}
            )
        return attrs


class SetupAreaSerializer(serializers.Serializer[dict[str, Any]]):
    """Status of one foundational section of the institution (see selectors.SETUP_AREAS)."""

    code = serializers.CharField()
    mandatory = serializers.BooleanField(help_text="Needed for the platform to operate.")
    requires = serializers.ListField(child=serializers.CharField())
    status = serializers.ChoiceField(
        choices=["complete", "missing", "inactive_only", "no_permission"]
    )
    total = serializers.IntegerField(allow_null=True)
    active = serializers.IntegerField(allow_null=True)
    can_view = serializers.BooleanField()
    can_add = serializers.BooleanField()
