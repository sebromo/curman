"""Scoped API endpoints for the indicator catalog and its observation history."""

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet, convert_errors
from apps.organization.models import OrganizationalUnit

from . import analytics, selectors, services
from .models import IndicatorDefinition, IndicatorObservation, ObservationImport, ValidationDecision
from .serializers import (
    IndicatorDefinitionSerializer,
    IndicatorObservationRevisionSerializer,
    IndicatorObservationSerializer,
    NewVersionSerializer,
    ObservationInputSerializer,
    ObservationRevisionInputSerializer,
)

MODULE = "indicators"
VIEW_DEFINITION = "indicators.view_indicatordefinition"
CHANGE_DEFINITION = "indicators.change_indicatordefinition"
VIEW_OBSERVATION = "indicators.view_indicatorobservation"
CHANGE_OBSERVATION = "indicators.change_indicatorobservation"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class TrendPointSerializer(serializers.Serializer[None]):
    observation = serializers.IntegerField()
    period = serializers.CharField()
    value = serializers.CharField(allow_null=True)
    qualitative_value = serializers.CharField()
    numerator = serializers.CharField(allow_null=True)
    denominator = serializers.CharField(allow_null=True)
    revisions = serializers.IntegerField()
    validation = serializers.CharField()
    alert_level = serializers.CharField()
    definition_version = serializers.IntegerField()
    data_source = serializers.CharField()


class TrendSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    unit_label = serializers.CharField()
    measurement_type = serializers.CharField()
    unit = serializers.CharField()
    direction = serializers.CharField()
    frequency = serializers.CharField()
    target = serializers.CharField(allow_null=True)
    baseline = serializers.CharField(allow_null=True)
    baseline_period = serializers.CharField()
    threshold_warning = serializers.CharField(allow_null=True)
    threshold_critical = serializers.CharField(allow_null=True)
    definition_versions = serializers.ListField(child=serializers.IntegerField())
    comparable = serializers.BooleanField()
    points = TrendPointSerializer(many=True)


class ValidateSerializer(serializers.Serializer[None]):
    decision = serializers.ChoiceField(choices=ValidationDecision.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class ImportRowDataSerializer(serializers.Serializer[None]):
    value = serializers.CharField(allow_null=True)
    numerator = serializers.CharField(allow_null=True)
    denominator = serializers.CharField(allow_null=True)
    qualitative_value = serializers.CharField(allow_null=True)
    data_source = serializers.CharField(allow_null=True, source="source")
    notes = serializers.CharField(allow_null=True)


class ImportRowSerializer(serializers.Serializer[None]):
    line = serializers.IntegerField()
    period = serializers.CharField()
    unit = serializers.IntegerField(allow_null=True)
    unit_code = serializers.CharField()
    observation = serializers.IntegerField(allow_null=True)
    computed_value = serializers.CharField(allow_null=True)
    values = ImportRowDataSerializer(source="data")
    problems = serializers.ListField(child=serializers.CharField(), source="errors")


class ImportLineErrorSerializer(serializers.Serializer[None]):
    line = serializers.IntegerField()
    problems = serializers.ListField(child=serializers.CharField(), source="errors")


class ImportSerializer(serializers.ModelSerializer[ObservationImport]):
    uploaded_by_username = serializers.CharField(source="uploaded_by.username", read_only=True)
    definition_code = serializers.CharField(source="definition.code", read_only=True)
    rows = ImportRowSerializer(many=True, read_only=True)
    line_errors = ImportLineErrorSerializer(many=True, read_only=True, source="errors")
    created_observations = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    created_revisions = serializers.ListField(child=serializers.IntegerField(), read_only=True)

    class Meta:
        model = ObservationImport
        fields = [
            "id",
            "definition",
            "definition_code",
            "filename",
            "sha256",
            "status",
            "rows",
            "line_errors",
            "created_observations",
            "created_revisions",
            "uploaded_by_username",
            "created_at",
            "applied_at",
        ]
        read_only_fields = fields


class ImportUploadSerializer(serializers.Serializer[None]):
    definition = serializers.IntegerField()
    mode = serializers.ChoiceField(choices=["create", "revise"], default="create")
    file = serializers.FileField()


class ObservationImportViewSet(ScopedReadOnlyViewSet):
    """Upload (preview), then apply or discard. History stays listed."""

    module_code = MODULE
    queryset = ObservationImport.objects.select_related(
        "definition__responsible_unit", "uploaded_by"
    )
    serializer_class = ImportSerializer
    unit_field = "definition__responsible_unit"
    filter_fields = ("definition", "status")
    action_permissions = {
        "upload": "indicators.add_indicatorobservation",
        "apply": "indicators.add_indicatorobservation",
        "discard": "indicators.add_indicatorobservation",
    }

    def required_permission(self) -> str | None:
        if self.action in ("list", "retrieve"):
            return VIEW_OBSERVATION
        return super().required_permission()

    @extend_schema(
        request={"multipart/form-data": ImportUploadSerializer}, responses={201: ImportSerializer}
    )
    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser])
    def upload(self, request: Request) -> Response:
        body = ImportUploadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        upload = body.validated_data["file"]
        batch = _domain(
            lambda: analytics.preview_import(
                definition_id=body.validated_data["definition"],
                filename=upload.name or "import.csv",
                content=upload.read(analytics.MAX_IMPORT_BYTES + 1),
                mode=body.validated_data["mode"],
                actor=self.actor,
            )
        )
        return Response(ImportSerializer(batch).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=ImportSerializer)
    @action(detail=True, methods=["post"])
    def apply(self, request: Request, pk: str | None = None) -> Response:
        batch = _domain(
            lambda: analytics.apply_import(import_id=self.get_object().pk, actor=self.actor)
        )
        return Response(ImportSerializer(batch).data)

    @extend_schema(request=None, responses=ImportSerializer)
    @action(detail=True, methods=["post"])
    def discard(self, request: Request, pk: str | None = None) -> Response:
        batch = _domain(
            lambda: analytics.discard_import(import_id=self.get_object().pk, actor=self.actor)
        )
        return Response(ImportSerializer(batch).data)


class IndicatorDefinitionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = IndicatorDefinition.objects.select_related("responsible_unit", "created_by")
    serializer_class = IndicatorDefinitionSerializer
    unit_field = "responsible_unit"
    search_fields = ("code", "name", "definition", "dimension")
    filter_fields = ("status", "is_current", "responsible_unit", "measurement_type", "frequency")
    http_method_names = ["get", "post", "patch", "head", "options"]
    action_permissions = {
        "publish": "indicators.publish_indicatordefinition",
        "new_version": CHANGE_DEFINITION,
        "retire": CHANGE_DEFINITION,
        "trend": VIEW_DEFINITION,
    }

    @extend_schema(
        parameters=[OpenApiParameter("unit", int, required=False)],
        responses=TrendSerializer,
    )
    @action(detail=True, methods=["get"])
    def trend(self, request: Request, pk: str | None = None) -> Response:
        definition = self.get_object()
        unit = None
        if request.query_params.get("unit"):
            unit = get_object_or_404(OrganizationalUnit, pk=request.query_params["unit"])
        return Response(
            _domain(lambda: analytics.trend(definition=definition, unit=unit, actor=self.actor))
        )

    def get_queryset(self) -> Any:
        return selectors.definitions().filter(pk__in=super().get_queryset().values("pk"))

    def perform_create(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.create_definition(
                data=dict(serializer.validated_data), actor=self.actor
            )
        )

    def perform_update(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.update_definition(
                definition_id=serializer.instance.pk,
                data=dict(serializer.validated_data),
                actor=self.actor,
            )
        )

    def _fresh(self, pk: int) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @extend_schema(request=None, responses=IndicatorDefinitionSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        definition = self.get_object()
        published = _domain(
            lambda: services.publish_definition(definition_id=definition.pk, actor=self.actor)
        )
        return self._fresh(published.pk)

    @extend_schema(request=NewVersionSerializer, responses=IndicatorDefinitionSerializer)
    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request: Request, pk: str | None = None) -> Response:
        definition = self.get_object()
        data = NewVersionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = _domain(
            lambda: services.new_definition_version(
                definition_id=definition.pk,
                change_reason=data.validated_data["change_reason"],
                actor=self.actor,
            )
        )
        return Response(self.get_serializer(version).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=IndicatorDefinitionSerializer)
    @action(detail=True, methods=["post"])
    def retire(self, request: Request, pk: str | None = None) -> Response:
        definition = self.get_object()
        retired = _domain(
            lambda: services.retire_definition(definition_id=definition.pk, actor=self.actor)
        )
        return self._fresh(retired.pk)


class IndicatorObservationViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = IndicatorObservation.objects.select_related(
        "definition", "responsible_unit", "created_by"
    )
    serializer_class = IndicatorObservationSerializer
    unit_field = "responsible_unit"
    filter_fields = ("definition", "period", "responsible_unit")
    search_fields = ("definition__code", "definition__name", "period")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {
        "revisions": VIEW_OBSERVATION,
        "revise": CHANGE_OBSERVATION,
        "validate": analytics.PERM_VALIDATE,
    }

    @extend_schema(request=ValidateSerializer, responses=IndicatorObservationSerializer)
    @action(detail=True, methods=["post"])
    def validate(self, request: Request, pk: str | None = None) -> Response:
        body = ValidateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        observation = self.get_object()
        _domain(
            lambda: analytics.validate_observation(
                observation_id=observation.pk,
                decision=body.validated_data["decision"],
                notes=body.validated_data["notes"],
                actor=self.actor,
            )
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=observation.pk)).data)

    @extend_schema(request=ObservationInputSerializer, responses=IndicatorObservationSerializer)
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        instance = serializer.instance
        if instance is None:
            raise RuntimeError("The observation service did not return a created record.")
        observation = selectors.observations().get(pk=instance.pk)
        output = IndicatorObservationSerializer(observation, context=self.get_serializer_context())
        return Response(output.data, status=status.HTTP_201_CREATED)

    def get_queryset(self) -> Any:
        return selectors.observations().filter(pk__in=super().get_queryset().values("pk"))

    def get_serializer_class(self) -> Any:
        if self.action == "create":
            return ObservationInputSerializer
        return self.serializer_class

    def perform_create(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        definition = data.pop("definition")
        unit = data.pop("responsible_unit", None)
        serializer.instance = _domain(
            lambda: services.record_observation(
                definition_id=definition.pk,
                period=data.pop("period"),
                responsible_unit_id=unit.pk if unit else None,
                data=data,
                actor=self.actor,
            )
        )

    @extend_schema(responses=IndicatorObservationRevisionSerializer(many=True))
    @action(detail=True, methods=["get"])
    def revisions(self, request: Request, pk: str | None = None) -> Response:
        observation = self.get_object()
        page = self.paginate_queryset(selectors.revisions(observation.pk))
        if page is None:
            raise RuntimeError("Indicator revision pagination is not configured.")
        return Response(
            self.get_paginated_response(
                IndicatorObservationRevisionSerializer(page, many=True).data
            ).data
        )

    @extend_schema(
        request=ObservationRevisionInputSerializer, responses=IndicatorObservationSerializer
    )
    @action(detail=True, methods=["post"])
    def revise(self, request: Request, pk: str | None = None) -> Response:
        observation = self.get_object()
        data = ObservationRevisionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        _domain(
            lambda: services.revise_observation(
                observation_id=observation.pk,
                data=dict(data.validated_data),
                actor=self.actor,
            )
        )
        refreshed = self.get_queryset().get(pk=observation.pk)
        return Response(self.get_serializer(refreshed).data)
