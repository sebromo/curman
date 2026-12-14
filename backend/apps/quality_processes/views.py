from typing import Any

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, OuterRef, QuerySet, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedViewSet, convert_errors
from apps.audit import services as audit
from apps.evidence.models import EvidenceLink
from common import exports

from . import archive, reports, retention, selectors, services
from .judgment_serializers import ProcessSnapshotSerializer
from .models import Finding, Participant, QualityProcess, Requirement, RetentionRule
from .serializers import (
    CreatedIdSerializer,
    DecisionRequestSerializer,
    EvaluationModelChoiceSerializer,
    ExternalDecisionSerializer,
    FindingSerializer,
    ImprovementPlanRequestSerializer,
    MappedSerializer,
    ParticipantSerializer,
    PinVersionSerializer,
    PreviousProcessLinksRequestSerializer,
    QualityProcessRelationSerializer,
    QualityProcessSerializer,
    ReadinessSerializer,
    RequirementSerializer,
    RetentionRuleSerializer,
    StatusChangeSerializer,
    TransitionSerializer,
)


class ComparisonRowSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    in_previous = serializers.BooleanField()
    name_changed = serializers.BooleanField()
    current_value = serializers.CharField(allow_null=True)
    current_level = serializers.CharField()
    previous_value = serializers.CharField(allow_null=True)
    previous_level = serializers.CharField()
    delta = serializers.CharField(allow_null=True)


class ProcessRefSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    name = serializers.CharField()


class ProcessComparisonSerializer(serializers.Serializer[None]):
    current = ProcessRefSerializer()
    previous = ProcessRefSerializer()
    warnings = serializers.ListField(child=serializers.CharField())
    comparable = serializers.BooleanField()
    requirements = ComparisonRowSerializer(many=True)
    only_in_previous = serializers.ListField(child=serializers.CharField())


MODULE = "quality_processes"
VIEW = "quality_processes.view_qualityprocess"
CHANGE = "quality_processes.change_qualityprocess"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class QualityProcessViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = retention.with_archived_at(
        QualityProcess.objects.select_related(
            "program",
            "responsible_unit",
            "process_type",
            "framework_version__framework",
            "evaluation_model",
            "decision",
        )
    )
    serializer_class = QualityProcessSerializer
    unit_field = "responsible_unit"
    search_fields = ("name", "description", "external_reference")
    filter_fields = (
        "kind",
        "status",
        "program",
        "responsible_unit",
        "subject_kind",
        "process_type",
    )
    action_permissions = {
        "pin_version": CHANGE,
        "evaluation_model": CHANGE,
        "map_requirements": CHANGE,
        "transition": "quality_processes.transition_qualityprocess",
        "readiness": VIEW,
        "dossier": VIEW,
        "report": VIEW,
        "archive_package": VIEW,
        "compare": VIEW,
        "history": VIEW,
        "snapshots": VIEW,
        "previous_processes": VIEW,
        "link_previous_processes": CHANGE,
        "decision": services.PERM_DECISION,
        "improvement_plan": CHANGE,
    }

    def perform_create(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        previous_processes = data.pop("previous_processes", [])
        relation_type = data.pop("previous_process_relation", "continuity")
        serializer.instance = _domain(
            lambda: services.create_process(
                data=data,
                actor=self.actor,
                previous_process_ids=[process.pk for process in previous_processes],
                relation_type=relation_type,
            )
        )

    def perform_update(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.update_process(
                process_id=serializer.instance.pk,
                data=dict(serializer.validated_data),
                actor=self.actor,
            )
        )

    def _fresh(self, pk: int) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @extend_schema(request=PinVersionSerializer, responses=QualityProcessSerializer)
    @action(detail=True, methods=["post"], url_path="pin-version")
    def pin_version(self, request: Request, pk: str | None = None) -> Response:
        body = PinVersionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        process = self.get_object()
        _domain(
            lambda: services.pin_framework_version(
                process_id=process.pk,
                version_id=body.validated_data.get("version"),
                reason=body.validated_data["reason"],
                include_unvalidated=body.validated_data["include_unvalidated"],
                actor=self.actor,
            )
        )
        return self._fresh(process.pk)

    @extend_schema(request=EvaluationModelChoiceSerializer, responses=QualityProcessSerializer)
    @action(detail=True, methods=["post"], url_path="evaluation-model")
    def evaluation_model(self, request: Request, pk: str | None = None) -> Response:
        body = EvaluationModelChoiceSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        process = self.get_object()
        _domain(
            lambda: services.set_evaluation_model(
                process_id=process.pk, model_id=body.validated_data["model"], actor=self.actor
            )
        )
        return self._fresh(process.pk)

    @extend_schema(request=None, responses=MappedSerializer)
    @action(detail=True, methods=["post"], url_path="map-requirements")
    def map_requirements(self, request: Request, pk: str | None = None) -> Response:
        process = self.get_object()
        created = _domain(
            lambda: services.map_requirements(process_id=process.pk, actor=self.actor)
        )
        return Response({"created": created})

    @extend_schema(request=TransitionSerializer, responses=QualityProcessSerializer)
    @action(detail=True, methods=["post"])
    def transition(self, request: Request, pk: str | None = None) -> Response:
        body = TransitionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        process = self.get_object()
        _domain(
            lambda: services.transition(
                process_id=process.pk,
                to_status=d["to_status"],
                notes=d["notes"],
                submitted_on=d.get("submitted_on"),
                external_reference=d["external_reference"],
                actor=self.actor,
            )
        )
        return self._fresh(process.pk)

    @extend_schema(responses=ReadinessSerializer)
    @action(detail=True, methods=["get"])
    def readiness(self, request: Request, pk: str | None = None) -> Response:
        return Response(selectors.readiness(self.get_object()))

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["get"])
    def dossier(self, request: Request, pk: str | None = None) -> Response:
        return Response(selectors.dossier(self.get_object()))

    @extend_schema(responses=StatusChangeSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request: Request, pk: str | None = None) -> Response:
        process = self.get_object()
        return Response(
            StatusChangeSerializer(process.history.select_related("actor"), many=True).data
        )

    @extend_schema(
        parameters=[OpenApiParameter("as", str, enum=["pdf", "xlsx", "csv"], required=False)],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"])
    def report(self, request: Request, pk: str | None = None) -> HttpResponse:
        process = self.get_object()
        fmt = request.query_params.get("as", "pdf")
        if fmt not in ("pdf", "xlsx", "csv"):
            raise ValidationError({"as": _("Choose pdf, xlsx or csv.")})
        content, content_type, filename = reports.render(process, fmt)
        audit.record(actor=self.actor, action="quality_process.report", entity=process, context=fmt)
        return exports.file_response(content, content_type, filename)

    @extend_schema(responses={(200, "application/zip"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path="archive-package")
    def archive_package(self, request: Request, pk: str | None = None) -> HttpResponse:
        """ZIP for the institution's records-management system: dossier, decisions, evidence
        files and a manifest with checksums. Only for archived processes."""
        process = self.get_object()
        content, filename = _domain(lambda: archive.package(process, self.actor))
        audit.record(actor=self.actor, action="quality_process.archive_package", entity=process)
        return exports.file_response(content, "application/zip", filename)

    @extend_schema(
        parameters=[OpenApiParameter("other", int, required=True)],
        responses=ProcessComparisonSerializer,
    )
    @action(detail=True, methods=["get"])
    def compare(self, request: Request, pk: str | None = None) -> Response:
        process = self.get_object()
        try:
            other_id = int(request.query_params.get("other", ""))
        except ValueError as exc:
            raise ValidationError({"other": _("Choose the process to compare with.")}) from exc
        other = get_object_or_404(self.get_queryset(), pk=other_id)
        return Response(reports.compare(process, other))

    @extend_schema(responses=ProcessSnapshotSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def snapshots(self, request: Request, pk: str | None = None) -> Response:
        process = self.get_object()
        return Response(
            ProcessSnapshotSerializer(process.snapshots.select_related("taken_by"), many=True).data
        )

    @extend_schema(responses=QualityProcessRelationSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="previous-processes")
    def previous_processes(self, request: Request, pk: str | None = None) -> Response:
        process = self.get_object()
        relations = process.previous_process_links.select_related("previous_process")
        page = self.paginate_queryset(relations)
        if page is not None:
            return self.get_paginated_response(
                QualityProcessRelationSerializer(page, many=True).data
            )
        return Response(QualityProcessRelationSerializer(relations, many=True).data)

    @extend_schema(
        request=PreviousProcessLinksRequestSerializer,
        responses=QualityProcessRelationSerializer(many=True),
    )
    @action(detail=True, methods=["post"], url_path="link-previous-processes")
    def link_previous_processes(self, request: Request, pk: str | None = None) -> Response:
        body = PreviousProcessLinksRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        process = self.get_object()
        relations = _domain(
            lambda: services.link_previous_processes(
                process_id=process.pk,
                previous_process_ids=body.validated_data["previous_processes"],
                relation_type=body.validated_data["previous_process_relation"],
                actor=self.actor,
            )
        )
        page = self.paginate_queryset(relations)
        if page is not None:
            return self.get_paginated_response(
                QualityProcessRelationSerializer(page, many=True).data
            )
        return Response(QualityProcessRelationSerializer(relations, many=True).data)

    @extend_schema(request=DecisionRequestSerializer, responses={201: ExternalDecisionSerializer})
    @action(detail=True, methods=["post"])
    def decision(self, request: Request, pk: str | None = None) -> Response:
        body = DecisionRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        recommendations = data.pop("recommendations", [])
        process = self.get_object()
        decision = _domain(
            lambda: services.record_decision(
                process_id=process.pk, data=data, recommendations=recommendations, actor=self.actor
            )
        )
        return Response(ExternalDecisionSerializer(decision).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ImprovementPlanRequestSerializer, responses={201: CreatedIdSerializer})
    @action(detail=True, methods=["post"], url_path="improvement-plan")
    def improvement_plan(self, request: Request, pk: str | None = None) -> Response:
        body = ImprovementPlanRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        process = self.get_object()
        plan_id = _domain(
            lambda: services.create_improvement_plan(
                process_id=process.pk,
                finding_ids=d["findings"],
                title=d["title"],
                start_date=d["start_date"],
                end_date=d["end_date"],
                actor=self.actor,
            )
        )
        return Response({"id": plan_id}, status=status.HTTP_201_CREATED)


class ParticipantViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Participant.objects.select_related("person", "process__responsible_unit")
    serializer_class = ParticipantSerializer
    unit_field = "process__responsible_unit"
    filter_fields = ("process", "role", "person")


class RequirementViewSet(ScopedViewSet):
    module_code = MODULE
    serializer_class = RequirementSerializer
    unit_field = "process__responsible_unit"
    filter_fields = ("process", "status", "depth", "parent")
    search_fields = ("code", "name")
    http_method_names = ["get", "put", "patch", "head", "options"]
    queryset = Requirement.objects.select_related("process__responsible_unit")

    def get_queryset(self) -> QuerySet[Any]:
        ct = ContentType.objects.get_for_model(Requirement)
        evidence = (
            EvidenceLink.objects.filter(target_type=ct, target_id=OuterRef("pk"))
            .values("target_id")
            .annotate(n=Count("id"))
            .values("n")
        )
        qs: QuerySet[Any] = super().get_queryset()
        annotated: QuerySet[Any] = qs.annotate(evidence_count=Coalesce(Subquery(evidence), 0))
        return annotated


class FindingViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Finding.objects.select_related("requirement", "process__responsible_unit")
    serializer_class = FindingSerializer
    unit_field = "process__responsible_unit"
    filter_fields = ("process", "kind", "source", "requirement")
    search_fields = ("description",)


class RetentionRuleViewSet(ScopedViewSet):
    """Retention periods per kind of process. Readable by whoever can see processes' rules;
    set only by institution-wide roles (see retention.save_rule)."""

    module_code = MODULE
    queryset = RetentionRule.objects.select_related("updated_by")
    serializer_class = RetentionRuleSerializer
    filter_fields = ("kind",)

    def perform_create(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: retention.save_rule(data=dict(serializer.validated_data), actor=self.actor)
        )

    def perform_update(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: retention.save_rule(
                data=dict(serializer.validated_data),
                actor=self.actor,
                rule_id=serializer.instance.pk,
            )
        )

    def perform_destroy(self, instance: RetentionRule) -> None:
        _domain(lambda: retention.delete_rule(rule_id=instance.pk, actor=self.actor))
