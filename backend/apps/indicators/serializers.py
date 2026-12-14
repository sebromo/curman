"""API representations and validation for indicator definitions and observations."""

from typing import Any

from django.utils.translation import gettext as _
from rest_framework import serializers

from apps.organization.models import OrganizationalUnit

from .models import (
    IndicatorDefinition,
    IndicatorObservation,
    IndicatorObservationRevision,
    MeasurementType,
)


class IndicatorDefinitionSerializer(serializers.ModelSerializer[IndicatorDefinition]):
    responsible_unit_label = serializers.CharField(
        source="responsible_unit.__str__", read_only=True
    )
    created_by_label = serializers.CharField(source="created_by.username", read_only=True)
    published_by_label = serializers.CharField(
        source="published_by.username", read_only=True, default=None, allow_null=True
    )
    observation_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = IndicatorDefinition
        fields = [
            "id",
            "code",
            "version",
            "name",
            "definition",
            "dimension",
            "measurement_type",
            "unit",
            "frequency",
            "source",
            "population",
            "numerator_definition",
            "denominator_definition",
            "target",
            "purpose",
            "direction",
            "baseline_value",
            "baseline_period",
            "threshold_warning",
            "threshold_critical",
            "calculation_rules",
            "disaggregation",
            "framework_nodes",
            "responsible_person",
            "responsible_unit",
            "responsible_unit_label",
            "effective_from",
            "effective_until",
            "change_reason",
            "status",
            "is_current",
            "created_by",
            "created_by_label",
            "created_at",
            "published_by",
            "published_by_label",
            "published_at",
            "observation_count",
        ]
        read_only_fields = [
            "version",
            "status",
            "is_current",
            "created_by",
            "created_at",
            "published_by",
            "published_at",
            "observation_count",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        measurement_type = attrs.get(
            "measurement_type",
            self.instance.measurement_type if self.instance is not None else None,
        )
        numerator_definition = attrs.get(
            "numerator_definition",
            self.instance.numerator_definition if self.instance is not None else "",
        )
        denominator_definition = attrs.get(
            "denominator_definition",
            self.instance.denominator_definition if self.instance is not None else "",
        )
        if measurement_type in {
            MeasurementType.PERCENTAGE,
            MeasurementType.RATE,
            MeasurementType.RATIO,
        } and not (numerator_definition and denominator_definition):
            raise serializers.ValidationError(
                {
                    "numerator_definition": _(
                        "Calculated indicators must define their numerator and denominator."
                    )
                }
            )
        return attrs

    def validate_responsible_unit(self, value: OrganizationalUnit) -> OrganizationalUnit:
        if not value.is_active:
            raise serializers.ValidationError(_("The responsible unit is inactive."))
        return value


class IndicatorObservationRevisionSerializer(
    serializers.ModelSerializer[IndicatorObservationRevision]
):
    created_by_label = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = IndicatorObservationRevision
        fields = [
            "id",
            "revision",
            "value",
            "qualitative_value",
            "numerator",
            "denominator",
            "source",
            "notes",
            "created_by",
            "created_by_label",
            "created_at",
        ]
        read_only_fields = fields


class IndicatorObservationSerializer(serializers.ModelSerializer[IndicatorObservation]):
    definition_code = serializers.CharField(source="definition.code", read_only=True)
    definition_name = serializers.CharField(source="definition.name", read_only=True)
    unit_label = serializers.CharField(source="responsible_unit.__str__", read_only=True)
    latest_revision = serializers.SerializerMethodField()
    data_quality = serializers.SerializerMethodField()
    alert_level = serializers.SerializerMethodField()

    class Meta:
        model = IndicatorObservation
        fields = [
            "id",
            "definition",
            "definition_code",
            "definition_name",
            "period",
            "responsible_unit",
            "unit_label",
            "created_by",
            "created_at",
            "latest_revision",
            "data_quality",
            "alert_level",
        ]
        read_only_fields = fields

    def _latest_validation(self, obj: IndicatorObservation) -> Any:
        revision = next(iter(obj.revisions.all()), None)
        if revision is None:
            return None
        # Uses the prefetched validations (see selectors.observations); no query per row.
        return max(revision.validations.all(), key=lambda v: (v.occurred_at, v.pk), default=None)

    def get_data_quality(self, obj: IndicatorObservation) -> str:
        latest = self._latest_validation(obj)
        return latest.decision if latest else "pending"

    def get_alert_level(self, obj: IndicatorObservation) -> str:
        """warning or critical when the validated value crossed a threshold; none when it did
        not; blank while not validated."""
        latest = self._latest_validation(obj)
        return latest.alert_level if latest else ""

    def get_latest_revision(self, obj: IndicatorObservation) -> Any:
        revision = next(iter(obj.revisions.all()), None)
        return IndicatorObservationRevisionSerializer(revision).data if revision else None


class _SourceInputSerializer(serializers.Serializer[None]):
    source_value = serializers.CharField()

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        fields["source"] = fields.pop("source_value")
        return fields


class ObservationInputSerializer(_SourceInputSerializer):
    definition = serializers.PrimaryKeyRelatedField(queryset=IndicatorDefinition.objects.all())
    period = serializers.CharField(max_length=40)
    responsible_unit = serializers.PrimaryKeyRelatedField(
        queryset=OrganizationalUnit.objects.all(), required=False
    )
    value = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    numerator = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    denominator = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    qualitative_value = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_period(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError(_("Enter the period this observation represents."))
        return value.strip()

    def validate_source(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError(_("Describe the source of this observation."))
        return value.strip()


class ObservationRevisionInputSerializer(_SourceInputSerializer):
    value = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    numerator = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    denominator = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    qualitative_value = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_source(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError(_("Describe the source for this revision."))
        return value.strip()


class NewVersionSerializer(serializers.Serializer[None]):
    change_reason = serializers.CharField()

    def validate_change_reason(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError(_("Explain why a new version is needed."))
        return value.strip()
