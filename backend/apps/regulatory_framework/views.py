"""Read API for the regulatory framework plus its governance actions (review, validation,
publication, rule activation). Content is created and corrected through dataset imports and the
Django admin; publication and validation only through the services used here."""

from typing import Any, ClassVar

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet

from . import applicability, selectors, services
from .models import (
    ApplicabilityRule,
    FrameworkNode,
    ImportBatch,
    ProcessType,
    RegulatoryFramework,
    VerificationEvent,
)
from .serializers import (
    ApplicabilityResolutionSerializer,
    ApplicabilityRuleSerializer,
    FrameworkNodeSerializer,
    FrameworkTreeNodeSerializer,
    FrameworkVersionSerializer,
    ImportBatchSerializer,
    ProcessTypeSerializer,
    RegulatoryFrameworkSerializer,
    RegulatoryInstrumentSerializer,
    ResolveQuerySerializer,
    ReviewNotesSerializer,
    RuleActiveRequestSerializer,
    VerificationEventSerializer,
    VerificationRequestSerializer,
)

MODULE = "regulatory_framework"
VALIDATE = services.VALIDATE_PERMISSION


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


class InstrumentViewSet(VerifyMixin, ScopedReadOnlyViewSet):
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
    action_permissions = {"verify": VALIDATE}


class FrameworkViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = RegulatoryFramework.objects.prefetch_related("node_types")
    serializer_class = RegulatoryFrameworkSerializer
    search_fields = ("code", "name")
    filter_fields = ("domain",)


class VersionViewSet(VerifyMixin, ScopedReadOnlyViewSet):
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
    @action(detail=True, methods=["get"])
    def tree(self, request: Request, pk: str | None = None) -> Response:
        return Response(selectors.version_tree(self.get_object()))


class NodeViewSet(VerifyMixin, ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = FrameworkNode.objects.select_related("node_type", "source_instrument")
    serializer_class = FrameworkNodeSerializer
    verify_target = "node"
    search_fields = ("code", "name")
    filter_fields = ("version", "parent", "node_type", "verification_status")
    action_permissions = {"verify": VALIDATE}


class ProcessTypeViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = ProcessType.objects.all()
    serializer_class = ProcessTypeSerializer
    search_fields = ("code", "name")
    filter_fields = ("domain", "is_active")


class RuleViewSet(VerifyMixin, ScopedReadOnlyViewSet):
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
