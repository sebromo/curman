from typing import Any

from rest_framework import serializers

from .models import (
    AccessKind,
    ApplicabilityRule,
    DateBasis,
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    ImportBatch,
    InstrumentDocument,
    InstrumentRelation,
    InstrumentSource,
    ProcessType,
    RegulatoryFramework,
    RegulatoryInstrument,
    ResolutionRecord,
    SubjectKind,
    VerificationEvent,
    VerificationStatus,
    VersionStatus,
)
from .selectors import publication_blockers


class InstrumentSourceSerializer(serializers.ModelSerializer[InstrumentSource]):
    class Meta:
        model = InstrumentSource
        fields = ["id", "url", "publisher", "access_kind", "accessed_on", "notes"]


class InstrumentDocumentSerializer(serializers.ModelSerializer[InstrumentDocument]):
    uploaded_by_name = serializers.CharField(source="uploaded_by.__str__", read_only=True)
    verified_by_name = serializers.CharField(
        source="verified_by.__str__", read_only=True, allow_null=True, default=None
    )
    is_official_copy = serializers.BooleanField(read_only=True)

    class Meta:
        model = InstrumentDocument
        fields = [
            "id",
            "instrument",
            "original_filename",
            "content_type",
            "size",
            "sha256",
            "access_kind",
            "is_official_copy",
            "publisher",
            "source_url",
            "accessed_on",
            "notes",
            "uploaded_by",
            "uploaded_by_name",
            "uploaded_at",
            "verified_by",
            "verified_by_name",
            "verified_at",
            "verification_notes",
        ]
        read_only_fields = fields


class InstrumentDocumentUploadSerializer(serializers.Serializer[dict[str, object]]):
    file = serializers.FileField()
    access_kind = serializers.ChoiceField(choices=AccessKind.choices)
    publisher = serializers.CharField(max_length=200)
    source_url = serializers.URLField(max_length=500, required=False, allow_blank=True, default="")
    accessed_on = serializers.DateField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class DocumentVerificationSerializer(serializers.Serializer[dict[str, object]]):
    notes = serializers.CharField()


class InstrumentRelationSerializer(serializers.ModelSerializer[InstrumentRelation]):
    source_label = serializers.CharField(source="source.__str__", read_only=True)
    target_label = serializers.CharField(source="target.__str__", read_only=True)

    class Meta:
        model = InstrumentRelation
        fields = [
            "id",
            "source",
            "source_label",
            "target",
            "target_label",
            "relation_type",
            "notes",
        ]


class RegulatoryInstrumentSerializer(serializers.ModelSerializer[RegulatoryInstrument]):
    citation = serializers.CharField(source="__str__", read_only=True)
    sources = InstrumentSourceSerializer(many=True, read_only=True)
    documents = InstrumentDocumentSerializer(many=True, read_only=True)
    outgoing_relations = InstrumentRelationSerializer(many=True, read_only=True)
    incoming_relations = InstrumentRelationSerializer(many=True, read_only=True)

    class Meta:
        model = RegulatoryInstrument
        fields = [
            "id",
            "citation",
            "issuing_authority",
            "document_type",
            "number",
            "year",
            "official_name",
            "official_name_en",
            "summary",
            "summary_en",
            "issue_date",
            "publication_date",
            "gazette_reference",
            "effective_from",
            "effective_until",
            "source_url",
            "source_kind",
            "legal_status",
            "verification_status",
            "provenance_notes",
            "sources",
            "documents",
            "outgoing_relations",
            "incoming_relations",
        ]
        read_only_fields = ["verification_status"]


class FrameworkNodeTypeSerializer(serializers.ModelSerializer[FrameworkNodeType]):
    class Meta:
        model = FrameworkNodeType
        fields = ["id", "code", "name", "name_en", "level"]


class RegulatoryFrameworkSerializer(serializers.ModelSerializer[RegulatoryFramework]):
    node_types = FrameworkNodeTypeSerializer(many=True, read_only=True)

    class Meta:
        model = RegulatoryFramework
        fields = [
            "id",
            "code",
            "domain",
            "name",
            "name_en",
            "description",
            "description_en",
            "node_types",
        ]


class FrameworkVersionSerializer(serializers.ModelSerializer[FrameworkVersion]):
    framework_code = serializers.CharField(source="framework.code", read_only=True)
    framework_name = serializers.CharField(source="framework.name", read_only=True)
    node_count = serializers.IntegerField(read_only=True)
    pending_node_count = serializers.IntegerField(read_only=True)
    publication_blockers = serializers.SerializerMethodField()

    class Meta:
        model = FrameworkVersion
        fields = [
            "id",
            "framework",
            "framework_code",
            "framework_name",
            "label",
            "description",
            "description_en",
            "transitional_provisions",
            "instruments",
            "status",
            "verification_status",
            "effective_from",
            "effective_until",
            "supersedes",
            "published_at",
            "published_by",
            "node_count",
            "pending_node_count",
            "publication_blockers",
        ]
        read_only_fields = ["status", "verification_status", "published_at", "published_by"]

    def get_publication_blockers(self, obj: FrameworkVersion) -> list[str]:
        """Why the version cannot be published yet (empty when ready or already published)."""
        if obj.status not in (VersionStatus.DRAFT, VersionStatus.IN_REVIEW):
            return []
        return publication_blockers(obj)


class FrameworkNodeSerializer(serializers.ModelSerializer[FrameworkNode]):
    node_type_code = serializers.CharField(source="node_type.code", read_only=True)
    source_label = serializers.SerializerMethodField()

    class Meta:
        model = FrameworkNode
        fields = [
            "id",
            "version",
            "node_type",
            "node_type_code",
            "parent",
            "code",
            "name",
            "name_en",
            "description",
            "description_en",
            "position",
            "source_instrument",
            "source_label",
            "source_reference",
            "verification_status",
        ]
        read_only_fields = ["verification_status"]

    def get_source_label(self, obj: FrameworkNode) -> str:
        return str(obj.source_instrument) if obj.source_instrument_id else ""


class FrameworkTreeNodeSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    parent_id = serializers.IntegerField(allow_null=True)
    depth = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()
    name_en = serializers.CharField()
    node_type_code = serializers.CharField()
    source_reference = serializers.CharField()
    verification_status = serializers.ChoiceField(choices=VerificationStatus.choices)


class ProcessTypeSerializer(serializers.ModelSerializer[ProcessType]):
    class Meta:
        model = ProcessType
        fields = ["id", "code", "domain", "name", "name_en", "description", "is_active"]


class ApplicabilityRuleSerializer(serializers.ModelSerializer[ApplicabilityRule]):
    process_type_code = serializers.CharField(source="process_type.code", read_only=True)
    version_label = serializers.CharField(source="framework_version.__str__", read_only=True)
    source_label = serializers.CharField(source="source_instrument.__str__", read_only=True)

    class Meta:
        model = ApplicabilityRule
        fields = [
            "id",
            "code",
            "process_type",
            "process_type_code",
            "framework_version",
            "version_label",
            "subject_kind",
            "date_basis",
            "applies_from",
            "applies_until",
            "effect",
            "priority",
            "source_instrument",
            "source_label",
            "source_reference",
            "basis",
            "notes",
            "notes_en",
            "verification_status",
            "is_active",
        ]
        read_only_fields = ["verification_status"]


class ImportBatchSerializer(serializers.ModelSerializer[ImportBatch]):
    imported_by_username = serializers.CharField(source="imported_by.username", read_only=True)

    class Meta:
        model = ImportBatch
        fields = [
            "id",
            "dataset_code",
            "dataset_version",
            "file_name",
            "sha256",
            "status",
            "imported_by",
            "imported_by_username",
            "imported_at",
            "counts",
            "changes",
            "conflicts",
        ]


class VerificationEventSerializer(serializers.ModelSerializer[VerificationEvent]):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = VerificationEvent
        fields = [
            "id",
            "instrument",
            "version",
            "node",
            "rule",
            "from_status",
            "to_status",
            "notes",
            "actor",
            "actor_username",
            "occurred_at",
        ]


class VerificationRequestSerializer(serializers.Serializer[Any]):
    to_status = serializers.ChoiceField(choices=VerificationStatus.choices)
    notes = serializers.CharField(max_length=4000)


class ReviewNotesSerializer(serializers.Serializer[Any]):
    notes = serializers.CharField(max_length=4000)


class RuleActiveRequestSerializer(serializers.Serializer[Any]):
    is_active = serializers.BooleanField()
    notes = serializers.CharField(max_length=4000)


class ResolveQuerySerializer(serializers.Serializer[Any]):
    process_type = serializers.SlugField()
    reference_date = serializers.DateField()
    subject_kind = serializers.ChoiceField(choices=SubjectKind.choices, default=SubjectKind.ANY)
    date_basis = serializers.ChoiceField(choices=DateBasis.choices, default=DateBasis.FILING_DATE)
    include_unvalidated = serializers.BooleanField(default=False)
    pinned_version = serializers.IntegerField(required=False)
    as_of = serializers.DateField(required=False)


class ApplicabilityExclusionSerializer(serializers.Serializer[Any]):
    rule = ApplicabilityRuleSerializer()
    reason = serializers.CharField()


class ApplicabilityResolutionSerializer(serializers.Serializer[Any]):
    outcome = serializers.ChoiceField(
        choices=["resolved", "choice_required", "ambiguous", "no_rule"]
    )
    version = FrameworkVersionSerializer(allow_null=True)
    effect = serializers.CharField()
    decisive_rules = ApplicabilityRuleSerializer(many=True)
    options = FrameworkVersionSerializer(many=True)
    considered = ApplicabilityRuleSerializer(many=True)
    excluded = ApplicabilityExclusionSerializer(many=True)
    provisional = serializers.BooleanField()
    interpretive = serializers.BooleanField()
    pinned_version_id = serializers.IntegerField(allow_null=True)
    pinned_differs = serializers.BooleanField(allow_null=True)
    warnings = serializers.ListField(child=serializers.CharField())
    as_of = serializers.DateField()


class ResolutionRecordSerializer(serializers.ModelSerializer[ResolutionRecord]):
    process_type_code = serializers.CharField(source="process_type.code", read_only=True)
    version_label = serializers.CharField(
        source="version.__str__", read_only=True, default=None, allow_null=True
    )
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = ResolutionRecord
        fields = [
            "id",
            "process_type",
            "process_type_code",
            "reference_date",
            "as_of",
            "subject_kind",
            "date_basis",
            "include_unvalidated",
            "min_verification",
            "outcome",
            "version",
            "version_label",
            "provisional",
            "interpretive",
            "subject_reference",
            "purpose",
            "snapshot",
            "recorded_by_username",
            "recorded_at",
        ]
        read_only_fields = fields


class RecordResolutionRequestSerializer(ResolveQuerySerializer):
    subject_reference = serializers.CharField(max_length=200, required=False, default="")
    purpose = serializers.CharField(required=False, default="", allow_blank=True)
