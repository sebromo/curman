import datetime
from typing import Any

from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers

from . import retention
from .models import (
    ExternalDecision,
    Finding,
    FindingSource,
    Participant,
    ProcessRelationType,
    ProcessStatus,
    QualityProcess,
    QualityProcessRelation,
    Requirement,
    RetentionRule,
    StatusChange,
)


class ExternalDecisionSerializer(serializers.ModelSerializer[ExternalDecision]):
    class Meta:
        model = ExternalDecision
        fields = [
            "id",
            "outcome",
            "resolution_number",
            "resolution_date",
            "valid_years",
            "valid_until",
            "notes",
            "recorded_at",
        ]
        read_only_fields = ["id", "recorded_at"]


class QualityProcessSerializer(serializers.ModelSerializer[QualityProcess]):
    previous_processes = serializers.PrimaryKeyRelatedField(
        queryset=QualityProcess.objects.all(), many=True, required=False, write_only=True
    )
    previous_process_relation = serializers.ChoiceField(
        choices=ProcessRelationType.choices, required=False, write_only=True
    )
    program_label = serializers.CharField(source="program", read_only=True, allow_null=True)
    unit_label = serializers.CharField(source="responsible_unit.__str__", read_only=True)
    period_label = serializers.CharField(source="period", read_only=True, allow_null=True)
    process_type_code = serializers.CharField(
        source="process_type.code", read_only=True, default=None, allow_null=True
    )
    framework_version_label = serializers.CharField(
        source="framework_version", read_only=True, allow_null=True
    )
    evaluation_model_label = serializers.CharField(
        source="evaluation_model", read_only=True, allow_null=True
    )
    decision = ExternalDecisionSerializer(read_only=True, allow_null=True)
    archived_at = serializers.DateTimeField(read_only=True, allow_null=True, default=None)
    retention_until = serializers.SerializerMethodField()
    retention_reached = serializers.SerializerMethodField()

    class Meta:
        model = QualityProcess
        fields = [
            "id",
            "kind",
            "process_type",
            "process_type_code",
            "subject_kind",
            "program",
            "program_label",
            "responsible_unit",
            "unit_label",
            "period",
            "period_label",
            "name",
            "description",
            "reference_date",
            "planned_start",
            "planned_end",
            "observation_start",
            "observation_end",
            "objectives",
            "cutoff_date",
            "judgment_depth",
            "previous_processes",
            "previous_process_relation",
            "framework_version",
            "framework_version_label",
            "pin_resolution",
            "pin_provisional",
            "pin_reason",
            "evaluation_model",
            "evaluation_model_label",
            "evaluation",
            "status",
            "submitted_on",
            "external_reference",
            "decision",
            "created_at",
            "archived_at",
            "retention_until",
            "retention_reached",
        ]
        read_only_fields = [
            "framework_version",
            "pin_resolution",
            "pin_provisional",
            "pin_reason",
            "evaluation_model",
            "evaluation",
            "status",
            "submitted_on",
            "external_reference",
            "created_at",
        ]
        extra_kwargs = {"responsible_unit": {"required": False}}

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            for name in ("kind", "process_type", "subject_kind", "program", "responsible_unit"):
                fields[name].read_only = True
            fields["previous_processes"].read_only = True
            fields["previous_process_relation"].read_only = True
        return fields

    def _retention(self, obj: QualityProcess) -> datetime.date | None:
        # Loaded once per response: the context is shared by every row of a list.
        cache: dict[str, Any] = self.context  # type: ignore[assignment]
        rules = cache.get("retention_rules")
        if rules is None:
            rules = cache["retention_rules"] = retention.rules_by_kind()
        return retention.retention_until(obj.kind, getattr(obj, "archived_at", None), rules)

    def get_retention_until(self, obj: QualityProcess) -> datetime.date | None:
        """End of the retention period set for this kind of process, counted from archiving."""
        return self._retention(obj)

    def get_retention_reached(self, obj: QualityProcess) -> bool:
        until = self._retention(obj)
        return until is not None and until <= timezone.localdate()


class RetentionRuleSerializer(serializers.ModelSerializer[RetentionRule]):
    updated_by_username = serializers.CharField(source="updated_by.username", read_only=True)

    class Meta:
        model = RetentionRule
        fields = [
            "id",
            "kind",
            "retention_years",
            "basis",
            "disposition",
            "updated_by_username",
            "updated_at",
        ]


class StatusChangeSerializer(serializers.ModelSerializer[StatusChange]):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = StatusChange
        fields = ["id", "from_status", "to_status", "notes", "actor_username", "occurred_at"]


class QualityProcessRelationSerializer(serializers.ModelSerializer[QualityProcessRelation]):
    previous_process_name = serializers.CharField(source="previous_process.name", read_only=True)
    previous_process_status = serializers.CharField(
        source="previous_process.status", read_only=True
    )
    previous_process_kind = serializers.CharField(source="previous_process.kind", read_only=True)
    previous_process_reference_date = serializers.DateField(
        source="previous_process.reference_date", read_only=True, allow_null=True
    )
    previous_process_relation = serializers.CharField(source="relation_type", read_only=True)

    class Meta:
        model = QualityProcessRelation
        fields = [
            "id",
            "previous_process",
            "previous_process_name",
            "previous_process_status",
            "previous_process_kind",
            "previous_process_reference_date",
            "previous_process_relation",
            "created_at",
        ]
        read_only_fields = fields


class PreviousProcessLinksRequestSerializer(serializers.Serializer[dict[str, Any]]):
    previous_processes = serializers.ListField(
        child=serializers.IntegerField(min_value=1), allow_empty=True
    )
    previous_process_relation = serializers.ChoiceField(choices=ProcessRelationType.choices)


class ParticipantSerializer(serializers.ModelSerializer[Participant]):
    person_label = serializers.CharField(source="person.__str__", read_only=True)

    class Meta:
        model = Participant
        fields = [
            "id",
            "process",
            "person",
            "person_label",
            "role",
            "responsibilities",
            "start_date",
            "end_date",
        ]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["process"].read_only = True
        return fields


class RequirementSerializer(serializers.ModelSerializer[Requirement]):
    evidence_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Requirement
        fields = [
            "id",
            "process",
            "framework_node",
            "parent",
            "code",
            "name",
            "depth",
            "position",
            "status",
            "responsible",
            "notes",
            "not_applicable_reason",
            "evidence_count",
        ]
        read_only_fields = [
            "process",
            "framework_node",
            "parent",
            "code",
            "name",
            "depth",
            "position",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        status = attrs.get("status", getattr(self.instance, "status", None))
        reason = attrs.get(
            "not_applicable_reason", getattr(self.instance, "not_applicable_reason", "")
        )
        if status == "not_applicable" and not reason.strip():
            raise serializers.ValidationError(
                {"not_applicable_reason": _("Explain why the requirement does not apply.")}
            )
        return attrs


class FindingSerializer(serializers.ModelSerializer[Finding]):
    requirement_code = serializers.CharField(
        source="requirement.code", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = Finding
        fields = [
            "id",
            "process",
            "requirement",
            "requirement_code",
            "kind",
            "source",
            "description",
            "improvement_plan",
            "improvement_action",
            "created_at",
        ]
        read_only_fields = ["improvement_plan", "improvement_action", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        process = attrs.get("process", getattr(self.instance, "process", None))
        requirement = attrs.get("requirement")
        if requirement is not None and process is not None and requirement.process_id != process.pk:
            raise serializers.ValidationError(
                {"requirement": _("The requirement belongs to another process.")}
            )
        if attrs.get("source") == FindingSource.EXTERNAL_DECISION:
            raise serializers.ValidationError(
                {"source": _("External recommendations are recorded with the decision.")}
            )
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Finding:
        validated_data["created_by"] = self.context["request"].user
        return super().create(validated_data)


class PinVersionSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    include_unvalidated = serializers.BooleanField(default=False)


class EvaluationModelChoiceSerializer(serializers.Serializer[None]):
    model = serializers.IntegerField()


class TransitionSerializer(serializers.Serializer[None]):
    to_status = serializers.ChoiceField(choices=ProcessStatus.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    submitted_on = serializers.DateField(required=False, allow_null=True)
    external_reference = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=120
    )


class DecisionRequestSerializer(ExternalDecisionSerializer):
    recommendations = serializers.ListField(
        child=serializers.CharField(), required=False, default=list
    )

    class Meta(ExternalDecisionSerializer.Meta):
        fields = [*ExternalDecisionSerializer.Meta.fields, "recommendations"]


class ImprovementPlanRequestSerializer(serializers.Serializer[None]):
    findings = serializers.ListField(child=serializers.IntegerField(), min_length=1)
    title = serializers.CharField(max_length=300)
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class CreatedIdSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()


class MappedSerializer(serializers.Serializer[None]):
    created = serializers.IntegerField()


class TransitionOptionSerializer(serializers.Serializer[None]):
    to = serializers.CharField()
    blockers = serializers.ListField(child=serializers.CharField())


class ReadinessSerializer(serializers.Serializer[None]):
    requirement_count = serializers.IntegerField()
    by_status = serializers.DictField(child=serializers.IntegerField())
    ready_percent = serializers.FloatField(allow_null=True)
    without_evidence = serializers.ListField(child=serializers.CharField())
    with_unverified_evidence = serializers.ListField(child=serializers.CharField())
    findings = serializers.DictField(child=serializers.IntegerField())
    pin_provisional = serializers.BooleanField()
    transitions = TransitionOptionSerializer(many=True)
