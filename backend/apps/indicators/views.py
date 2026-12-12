"""Scoped API endpoints for the indicator catalog and its observation history."""

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedViewSet, convert_errors

from . import selectors, services
from .models import IndicatorDefinition, IndicatorObservation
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
    }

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
    }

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
