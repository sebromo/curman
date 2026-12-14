"""API for the regulatory framework: content editing (``editorial.save_content``), governance
actions (review, validation, publication, rule activation) and the applicability engine.
Validation and publication only through the services used here."""

from typing import Any, ClassVar

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models
from django.http import FileResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet, convert_errors
from apps.audit import services as audit
from common.uploads import private_storage

from . import applicability, editorial, selectors, services
from .models import (
    ApplicabilityRule,
    FrameworkNode,
    ImportBatch,
    InstrumentDocument,
    ProcessType,
    RegulatoryFramework,
    ResolutionRecord,
    VerificationEvent,
)
from .serializers import (
    ApplicabilityResolutionSerializer,
    ApplicabilityRuleSerializer,
    DocumentVerificationSerializer,
    FrameworkNodeSerializer,
    FrameworkTreeNodeSerializer,
    FrameworkVersionSerializer,
    ImportBatchSerializer,
    InstrumentDocumentSerializer,
    InstrumentDocumentUploadSerializer,
    ProcessTypeSerializer,
    RecordResolutionRequestSerializer,
    RegulatoryFrameworkSerializer,
    RegulatoryInstrumentSerializer,
    ResolutionRecordSerializer,
    ResolveQuerySerializer,
    ReviewNotesSerializer,
    RuleActiveRequestSerializer,
    VerificationEventSerializer,
    VerificationRequestSerializer,
)

MODULE = "regulatory_framework"
VALIDATE = services.VALIDATE_PERMISSION


class EditorialMixin:
    """Create/update through ``editorial.save_content`` (permission, re-validation, audit)."""

    def _save(self, serializer: Any, instance: models.Model | None) -> None:
        try:
            obj = editorial.save_content(
                model=self.queryset.model,  # type: ignore[attr-defined]
                instance=instance,
                data=dict(serializer.validated_data),
                actor=self.actor,  # type: ignore[attr-defined]
            )
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        serializer.instance = obj

    def perform_create(self, serializer: Any) -> None:
        self._save(serializer, None)

    def perform_update(self, serializer: Any) -> None:
        self._save(serializer, serializer.instance)


class VerifyMixin:
    """Adds POST {id}/verify/ for records with a verification status."""

    verify_target: ClassVar[str]

    @extend_schema(request=VerificationRequestSerializer, responses=VerificationEventSerializer)
    @action(detail=True, methods=["post"])
    def verify(self, request: Request, pk: str | None = None) -> Response:
        body = VerificationRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        event = services.set_verification_status(
            target=self.verify_target,
            target_id=self.get_object().pk,  # type: ignore[attr-defined]
            to_status=body.validated_data["to_status"],
            notes=body.validated_data["notes"],
            actor=self.actor,  # type: ignore[attr-defined]
        )
        return Response(VerificationEventSerializer(event).data)


class InstrumentViewSet(EditorialMixin, VerifyMixin, ScopedViewSet):
    module_code = MODULE
    queryset = selectors.instruments()
    serializer_class = RegulatoryInstrumentSerializer
    verify_target = "instrument"
    search_fields = ("official_name", "number", "issuing_authority", "summary")
    filter_fields = (
        "document_type",
        "legal_status",
        "verification_status",
        "source_kind",
        "year",
    )
    action_permissions = {"verify": VALIDATE, "documents": services.ADD_DOCUMENT_PERMISSION}

    @extend_schema(
        request={"multipart/form-data": InstrumentDocumentUploadSerializer},
        responses={201: InstrumentDocumentSerializer},
    )
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def documents(self, request: Request, pk: str | None = None) -> Response:
        """Upload a copy of the instrument's text (stored privately with its checksum)."""
        body = InstrumentDocumentUploadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        document = services.add_instrument_document(
            instrument_id=self.get_object().pk,
            upload=data["file"],
            access_kind=data["access_kind"],
            publisher=data["publisher"],
            source_url=data["source_url"],
            accessed_on=data["accessed_on"],
            notes=data["notes"],
            actor=self.actor,
        )
        return Response(InstrumentDocumentSerializer(document).data, status=201)


class InstrumentDocumentViewSet(ScopedReadOnlyViewSet):
    """Source documents are added through the instrument and never edited or deleted."""

    module_code = MODULE
    queryset = InstrumentDocument.objects.select_related("uploaded_by", "verified_by")
    serializer_class = InstrumentDocumentSerializer
    filter_fields = ("instrument", "access_kind")
    action_permissions = {
        "verify": VALIDATE,
        "download": "regulatory_framework.view_instrumentdocument",
    }

    @extend_schema(request=DocumentVerificationSerializer, responses=InstrumentDocumentSerializer)
    @action(detail=True, methods=["post"])
    def verify(self, request: Request, pk: str | None = None) -> Response:
        body = DocumentVerificationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        document = services.verify_instrument_document(
            document_id=self.get_object().pk,
            notes=body.validated_data["notes"],
            actor=self.actor,
        )
        return Response(self.get_serializer(document).data)

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    @action(detail=True, methods=["get"])
    def download(self, request: Request, pk: str | None = None) -> FileResponse:
        document = self.get_object()
        audit.record(
            actor=self.actor, action="regulatory.download_source_document", entity=document
        )
        response = FileResponse(
            private_storage().open(document.storage_path, "rb"),
            as_attachment=True,
            filename=document.original_filename,
            content_type=document.content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class FrameworkViewSet(EditorialMixin, ScopedViewSet):
    module_code = MODULE
    queryset = RegulatoryFramework.objects.prefetch_related("node_types")
    serializer_class = RegulatoryFrameworkSerializer
    search_fields = ("code", "name")
    filter_fields = ("domain",)


class VersionViewSet(EditorialMixin, VerifyMixin, ScopedViewSet):
    module_code = MODULE
    queryset = selectors.versions()
    serializer_class = FrameworkVersionSerializer
    verify_target = "version"
    search_fields = ("label", "framework__name", "framework__code")
    filter_fields = ("framework", "status", "verification_status")
    action_permissions = {
        "verify": VALIDATE,
        "submit": services.CHANGE_VERSION_PERMISSION,
        "return_to_draft": services.CHANGE_VERSION_PERMISSION,
        "publish": services.PUBLISH_PERMISSION,
        "tree": "regulatory_framework.view_frameworknode",
    }

    def _fresh(self, pk: int) -> Response:
        return Response(self.get_serializer(selectors.versions().get(pk=pk)).data)

    @extend_schema(request=None, responses=FrameworkVersionSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: str | None = None) -> Response:
        version = services.submit_for_review(version_id=self.get_object().pk, actor=self.actor)
        return self._fresh(version.pk)

    @extend_schema(request=ReviewNotesSerializer, responses=FrameworkVersionSerializer)
    @action(detail=True, methods=["post"], url_path="return-to-draft")
    def return_to_draft(self, request: Request, pk: str | None = None) -> Response:
        body = ReviewNotesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        version = services.return_to_draft(
            version_id=self.get_object().pk, actor=self.actor, notes=body.validated_data["notes"]
        )
        return self._fresh(version.pk)

    @extend_schema(request=None, responses=FrameworkVersionSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        version = services.publish_version(version_id=self.get_object().pk, actor=self.actor)
        return self._fresh(version.pk)

    @extend_schema(request=None, responses=FrameworkTreeNodeSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def tree(self, request: Request, pk: str | None = None) -> Response:
        return Response(selectors.version_tree(self.get_object()))


class NodeViewSet(EditorialMixin, VerifyMixin, ScopedViewSet):
    module_code = MODULE
    queryset = FrameworkNode.objects.select_related("node_type", "source_instrument")
    serializer_class = FrameworkNodeSerializer
    verify_target = "node"
    search_fields = ("code", "name")
    filter_fields = ("version", "parent", "node_type", "verification_status")
    action_permissions = {"verify": VALIDATE}


class ProcessTypeViewSet(EditorialMixin, ScopedViewSet):
    module_code = MODULE
    queryset = ProcessType.objects.all()
    serializer_class = ProcessTypeSerializer
    search_fields = ("code", "name")
    filter_fields = ("domain", "is_active")


class RuleViewSet(EditorialMixin, VerifyMixin, ScopedViewSet):
    module_code = MODULE
    queryset = ApplicabilityRule.objects.select_related(
        "process_type", "framework_version__framework", "source_instrument"
    )
    serializer_class = ApplicabilityRuleSerializer
    verify_target = "rule"
    search_fields = ("code", "notes")
    filter_fields = (
        "process_type",
        "framework_version",
        "subject_kind",
        "verification_status",
        "is_active",
    )
    action_permissions = {
        "verify": VALIDATE,
        "set_active": "regulatory_framework.change_applicabilityrule",
        "resolve": "regulatory_framework.view_applicabilityrule",
    }

    @extend_schema(request=RuleActiveRequestSerializer, responses=ApplicabilityRuleSerializer)
    @action(detail=True, methods=["post"], url_path="set-active")
    def set_active(self, request: Request, pk: str | None = None) -> Response:
        body = RuleActiveRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        rule = services.set_rule_active(
            rule_id=self.get_object().pk,
            is_active=body.validated_data["is_active"],
            notes=body.validated_data["notes"],
            actor=self.actor,
        )
        return Response(self.get_serializer(rule).data)

    @extend_schema(
        parameters=[
            OpenApiParameter("process_type", str, required=True),
            OpenApiParameter("reference_date", str, required=True, description="YYYY-MM-DD"),
            OpenApiParameter("subject_kind", str),
            OpenApiParameter("date_basis", str),
            OpenApiParameter("include_unvalidated", bool),
            OpenApiParameter("pinned_version", int),
            OpenApiParameter("as_of", str, description="YYYY-MM-DD; default today"),
        ],
        responses=ApplicabilityResolutionSerializer,
    )
    @action(detail=False, methods=["get"])
    def resolve(self, request: Request) -> Response:
        """Which framework version governs a process (see applicability.py for the rules)."""
        query = ResolveQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data: dict[str, Any] = query.validated_data
        if not ProcessType.objects.filter(code=data["process_type"]).exists():
            raise serializers.ValidationError({"process_type": ["Unknown process type."]})
        result = applicability.resolve(
            process_type_code=data["process_type"],
            reference_date=data["reference_date"],
            subject_kind=data["subject_kind"],
            date_basis=data["date_basis"],
            include_unvalidated=data["include_unvalidated"],
            pinned_version_id=data.get("pinned_version"),
            as_of=data.get("as_of"),
        )
        version_ids = {r.framework_version_id for r in result.considered}
        version_ids |= {e.rule.framework_version_id for e in result.excluded}
        annotated = {v.pk: v for v in selectors.versions().filter(pk__in=version_ids)}
        if result.version is not None:
            result.version = annotated[result.version.pk]
        result.options = [annotated[v.pk] for v in result.options]
        return Response(ApplicabilityResolutionSerializer(result).data)


class ImportBatchViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = ImportBatch.objects.select_related("imported_by")
    serializer_class = ImportBatchSerializer
    filter_fields = ("dataset_code", "status")


class VerificationEventViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = VerificationEvent.objects.select_related("actor")
    serializer_class = VerificationEventSerializer
    filter_fields = ("instrument", "version", "node", "rule", "to_status")


class ResolutionRecordViewSet(ScopedReadOnlyViewSet):
    """Stored applicability answers. POST computes the current answer and keeps it."""

    module_code = MODULE
    queryset = ResolutionRecord.objects.select_related("process_type", "version", "recorded_by")
    serializer_class = ResolutionRecordSerializer
    filter_fields = ("process_type", "outcome", "version", "subject_kind")
    search_fields = ("subject_reference", "purpose")
    action_permissions = {"record": services.RECORD_PERMISSION}

    @extend_schema(
        request=RecordResolutionRequestSerializer, responses={201: ResolutionRecordSerializer}
    )
    @action(detail=False, methods=["post"])
    def record(self, request: Request) -> Response:
        body = RecordResolutionRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data: dict[str, Any] = body.validated_data
        if not ProcessType.objects.filter(code=data["process_type"]).exists():
            raise serializers.ValidationError({"process_type": ["Unknown process type."]})
        record = services.record_resolution(
            process_type_code=data["process_type"],
            reference_date=data["reference_date"],
            subject_kind=data["subject_kind"],
            date_basis=data["date_basis"],
            include_unvalidated=data["include_unvalidated"],
            as_of=data.get("as_of"),
            subject_reference=data["subject_reference"],
            purpose=data["purpose"],
            actor=self.actor,
        )
        return Response(ResolutionRecordSerializer(record).data, status=201)
