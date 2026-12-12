from decimal import Decimal
from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet

from . import services
from .models import (
    Evaluation,
    EvaluationCriterion,
    EvaluationModel,
    EvaluationResult,
    EvaluationScore,
)

MODULE = "evaluation_engine"


class EvaluationModelSerializer(serializers.ModelSerializer[EvaluationModel]):
    class Meta:
        model = EvaluationModel
        fields = [
            "id",
            "code",
            "version",
            "name",
            "name_en",
            "description",
            "status",
            "framework_version",
            "scale_min",
            "scale_max",
            "decimals",
            "missing_policy",
            "weight_tolerance",
            "published_at",
            "published_by",
        ]
        read_only_fields = ["status", "published_at", "published_by"]


class CriterionSerializer(serializers.ModelSerializer[EvaluationCriterion]):
    class Meta:
        model = EvaluationCriterion
        fields = [
            "id",
            "model",
            "parent",
            "code",
            "name",
            "name_en",
            "weight",
            "position",
            "framework_node",
        ]


class EvaluationSerializer(serializers.ModelSerializer[Evaluation]):
    class Meta:
        model = Evaluation
        fields = [
            "id",
            "model",
            "name",
            "period",
            "subject_unit",
            "status",
            "created_by",
            "created_at",
            "closed_at",
        ]
        read_only_fields = ["status", "created_by", "created_at", "closed_at"]


class ScoreSerializer(serializers.ModelSerializer[EvaluationScore]):
    class Meta:
        model = EvaluationScore
        fields = [
            "id",
            "evaluation",
            "criterion",
            "value",
            "applicable",
            "narrative",
            "evaluator",
            "updated_at",
        ]


class ScoreInputSerializer(serializers.Serializer[None]):
    criterion = serializers.IntegerField()
    value = serializers.DecimalField(
        max_digits=8, decimal_places=2, allow_null=True, required=False
    )
    applicable = serializers.BooleanField(default=True)
    narrative = serializers.CharField(allow_blank=True, default="")


class ReasonSerializer(serializers.Serializer[None]):
    reason = serializers.CharField(allow_blank=True, default="")


class ResultSerializer(serializers.ModelSerializer[EvaluationResult]):
    class Meta:
        model = EvaluationResult
        fields = [
            "id",
            "evaluation",
            "sequence",
            "total",
            "snapshot",
            "is_final",
            "reason",
            "calculated_by",
            "calculated_at",
        ]


class EvaluationModelViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = EvaluationModel.objects.all()
    serializer_class = EvaluationModelSerializer
    search_fields = ("code", "name")
    filter_fields = ("status", "code")
    action_permissions = {
        "publish": "evaluation_engine.publish_evaluationmodel",
        "new_version": "evaluation_engine.add_evaluationmodel",
    }

    @extend_schema(request=None, responses=EvaluationModelSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        model = services.publish_model(model_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(model).data)

    @extend_schema(request=None, responses=EvaluationModelSerializer)
    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request: Request, pk: str | None = None) -> Response:
        draft = services.new_model_version(model_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(draft).data, status=201)


class CriterionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = EvaluationCriterion.objects.all()
    serializer_class = CriterionSerializer
    search_fields = ("code", "name")
    filter_fields = ("model", "parent")
    action_permissions = {
        "create": "evaluation_engine.add_evaluationmodel",
        "update": "evaluation_engine.change_evaluationmodel",
        "partial_update": "evaluation_engine.change_evaluationmodel",
        "list": "evaluation_engine.view_evaluationmodel",
        "retrieve": "evaluation_engine.view_evaluationmodel",
    }


class EvaluationViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Evaluation.objects.select_related("model", "subject_unit")
    serializer_class = EvaluationSerializer
    unit_field = "subject_unit"
    search_fields = ("name", "period")
    filter_fields = ("status", "model", "subject_unit")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {
        "score": "evaluation_engine.change_evaluation",
        "calculate": "evaluation_engine.change_evaluation",
        "close": "evaluation_engine.close_evaluation",
    }

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        serializer.instance = services.start_evaluation(
            model_id=d["model"].pk,
            name=d["name"],
            period=d.get("period", ""),
            subject_unit_id=d["subject_unit"].pk,
            actor=self.actor,
        )

    @extend_schema(request=ScoreInputSerializer, responses=ScoreSerializer)
    @action(detail=True, methods=["post"])
    def score(self, request: Request, pk: str | None = None) -> Response:
        evaluation = self.get_object()
        data = ScoreInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        d = data.validated_data
        saved = services.record_score(
            evaluation_id=evaluation.pk,
            criterion_id=d["criterion"],
            value=d.get("value") if isinstance(d.get("value"), Decimal) else None,
            applicable=d["applicable"],
            narrative=d["narrative"],
            actor=self.actor,
        )
        return Response(ScoreSerializer(saved).data)

    @extend_schema(request=ReasonSerializer, responses=ResultSerializer)
    @action(detail=True, methods=["post"])
    def calculate(self, request: Request, pk: str | None = None) -> Response:
        data = ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = services.calculate_result(
            evaluation_id=self.get_object().pk,
            actor=self.actor,
            reason=data.validated_data["reason"],
        )
        return Response(ResultSerializer(result).data, status=201)

    @extend_schema(request=None, responses=ResultSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: str | None = None) -> Response:
        result = services.close_evaluation(evaluation_id=self.get_object().pk, actor=self.actor)
        return Response(ResultSerializer(result).data, status=201)


class ScoreViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = EvaluationScore.objects.select_related("evaluation__subject_unit")
    serializer_class = ScoreSerializer
    unit_field = "evaluation__subject_unit"
    filter_fields = ("evaluation",)
    action_permissions = {
        "list": "evaluation_engine.view_evaluation",
        "retrieve": "evaluation_engine.view_evaluation",
    }


class ResultViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = EvaluationResult.objects.select_related("evaluation__subject_unit")
    serializer_class = ResultSerializer
    unit_field = "evaluation__subject_unit"
    filter_fields = ("evaluation", "is_final")


router = DefaultRouter()
router.register("models", EvaluationModelViewSet, basename="evaluation-model")
router.register("criteria", CriterionViewSet, basename="evaluation-criterion")
router.register("evaluations", EvaluationViewSet, basename="evaluation")
router.register("scores", ScoreViewSet, basename="evaluation-score")
router.register("results", ResultViewSet, basename="evaluation-result")
urlpatterns = router.urls
