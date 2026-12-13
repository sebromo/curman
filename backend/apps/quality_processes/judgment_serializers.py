from typing import Any

from rest_framework import serializers

from .models import (
    AcademicJudgment,
    AssessmentAssignment,
    AssessmentRevision,
    ConsensusKind,
    Deliberation,
    DeliberationEntry,
    EntryKind,
    IndividualAssessment,
    ProcessSnapshot,
)


class AssessmentAssignmentSerializer(serializers.ModelSerializer[AssessmentAssignment]):
    assessor_label = serializers.CharField(source="assessor.__str__", read_only=True)
    requirement_code = serializers.CharField(
        source="requirement.code", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = AssessmentAssignment
        fields = [
            "id",
            "process",
            "requirement",
            "requirement_code",
            "assessor",
            "assessor_label",
            "due_date",
            "instructions",
            "is_active",
            "assigned_at",
            "ended_at",
        ]
        read_only_fields = ["is_active", "assigned_at", "ended_at"]


class IndividualAssessmentSerializer(serializers.ModelSerializer[IndividualAssessment]):
    assessor_label = serializers.CharField(source="assessor_person.__str__", read_only=True)
    requirement_code = serializers.CharField(source="requirement.code", read_only=True)
    requirement_name = serializers.CharField(source="requirement.name", read_only=True)

    class Meta:
        model = IndividualAssessment
        fields = [
            "id",
            "process",
            "requirement",
            "requirement_code",
            "requirement_name",
            "assessor_label",
            "status",
            "value",
            "level_label",
            "argument",
            "strengths",
            "weaknesses",
            "evidence_gaps",
            "improvement_proposals",
            "revision",
            "review_notes",
            "created_at",
            "updated_at",
            "submitted_at",
        ]
        read_only_fields = [
            "process",
            "status",
            "revision",
            "review_notes",
            "created_at",
            "updated_at",
            "submitted_at",
        ]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["requirement"].read_only = True
        return fields


class AssessmentRevisionSerializer(serializers.ModelSerializer[AssessmentRevision]):
    submitted_by_username = serializers.CharField(source="submitted_by.username", read_only=True)

    class Meta:
        model = AssessmentRevision
        fields = ["id", "revision", "data", "submitted_by_username", "submitted_at"]
        read_only_fields = fields


class LevelCountSerializer(serializers.Serializer[None]):
    level = serializers.CharField()
    count = serializers.IntegerField()


class AssessmentSummarySerializer(serializers.Serializer[None]):
    requirement = serializers.IntegerField()
    submitted = serializers.IntegerField()
    pending = serializers.IntegerField()
    values = serializers.ListField(child=serializers.CharField())
    min = serializers.CharField(allow_null=True)
    max = serializers.CharField(allow_null=True)
    mean = serializers.CharField(allow_null=True)
    median = serializers.CharField(allow_null=True)
    spread = serializers.CharField(allow_null=True)
    levels = LevelCountSerializer(many=True)


class CorrectionReasonSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(allow_blank=True, default="")


class NotesSerializer(serializers.Serializer[None]):
    notes = serializers.CharField(allow_blank=True, default="")


class DeliberationEntrySerializer(serializers.ModelSerializer[DeliberationEntry]):
    author_username = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = DeliberationEntry
        fields = ["id", "kind", "text", "proposed_value", "author_username", "created_at"]
        read_only_fields = ["id", "author_username", "created_at"]


class DeliberationEntryRequestSerializer(serializers.Serializer[None]):
    kind = serializers.ChoiceField(choices=EntryKind.choices)
    text = serializers.CharField()
    proposed_value = serializers.DecimalField(
        max_digits=8, decimal_places=2, required=False, allow_null=True
    )


class DeliberationSerializer(serializers.ModelSerializer[Deliberation]):
    requirement_code = serializers.CharField(source="requirement.code", read_only=True)
    requirement_name = serializers.CharField(source="requirement.name", read_only=True)
    committee_label = serializers.CharField(
        source="committee.__str__", read_only=True, default=None, allow_null=True
    )
    entries = DeliberationEntrySerializer(many=True, read_only=True)

    class Meta:
        model = Deliberation
        fields = [
            "id",
            "process",
            "requirement",
            "requirement_code",
            "requirement_name",
            "committee",
            "committee_label",
            "status",
            "consensus",
            "conclusion",
            "dissent_summary",
            "opened_at",
            "closed_at",
            "entries",
        ]
        read_only_fields = [
            "process",
            "status",
            "consensus",
            "conclusion",
            "dissent_summary",
            "opened_at",
            "closed_at",
        ]


class CloseDeliberationSerializer(serializers.Serializer[None]):
    consensus = serializers.ChoiceField(choices=ConsensusKind.choices)
    conclusion = serializers.CharField(allow_blank=True)
    dissent_summary = serializers.CharField(allow_blank=True, default="")


class AcademicJudgmentSerializer(serializers.ModelSerializer[AcademicJudgment]):
    requirement_code = serializers.CharField(source="requirement.code", read_only=True)
    requirement_name = serializers.CharField(source="requirement.name", read_only=True)
    committee_label = serializers.CharField(
        source="deciding_committee.__str__", read_only=True, default=None, allow_null=True
    )
    approved_by_username = serializers.CharField(
        source="approved_by.username", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = AcademicJudgment
        fields = [
            "id",
            "process",
            "requirement",
            "requirement_code",
            "requirement_name",
            "version",
            "status",
            "deliberation",
            "deciding_committee",
            "committee_label",
            "value",
            "level_label",
            "scale_description",
            "justification",
            "strengths",
            "findings",
            "opportunities",
            "decided_on",
            "supersedes",
            "correction_reason",
            "created_at",
            "approved_by_username",
            "approved_at",
        ]
        read_only_fields = [
            "process",
            "version",
            "status",
            "supersedes",
            "correction_reason",
            "created_at",
            "approved_at",
        ]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["requirement"].read_only = True
        return fields


class ProcessSnapshotSerializer(serializers.ModelSerializer[ProcessSnapshot]):
    taken_by_username = serializers.CharField(source="taken_by.username", read_only=True)

    class Meta:
        model = ProcessSnapshot
        fields = ["id", "moment", "data", "reason", "taken_by_username", "taken_at"]
        read_only_fields = fields
