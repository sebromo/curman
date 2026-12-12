from decimal import Decimal
from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet

from . import selectors, services
from .models import (
    Evaluation,
    EvaluationCriterion,
    EvaluationModel,
    EvaluationResult,
    EvaluationScore,
    EvaluatorAssignment,
    ResultBand,
    ScaleLevel,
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


class ScaleLevelSerializer(serializers.ModelSerializer[ScaleLevel]):
    class Meta:
        model = ScaleLevel
        fields = ["id", "model", "value", "label", "label_en", "description"]


class ResultBandSerializer(serializers.ModelSerializer[ResultBand]):
    class Meta:
        model = ResultBand
        fields = ["id", "model", "code", "label", "label_en", "min_value", "max_value"]


class AssignmentSerializer(serializers.ModelSerializer[EvaluatorAssignment]):
    evaluator_username = serializers.CharField(source="evaluator.username", read_only=True)
    criterion_code = serializers.CharField(
        source="criterion.code", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = EvaluatorAssignment
        fields = [
            "id",
            "evaluation",
            "evaluator",
            "evaluator_username",
            "criterion",
            "criterion_code",
            "is_active",
            "assigned_by",
            "assigned_at",
            "ended_at",
        ]
        read_only_fields = ["is_active", "assigned_by", "assigned_at", "ended_at"]


class EvaluatorCountSerializer(serializers.Serializer[None]):
    evaluator = serializers.CharField()
    count = serializers.IntegerField()


class ProgressSerializer(serializers.Serializer[None]):
    leaf_count = serializers.IntegerField()
    scored = serializers.IntegerField()
    not_applicable = serializers.IntegerField()
    missing = serializers.ListField(child=serializers.CharField())
    percent = serializers.FloatField()
    by_evaluator = EvaluatorCountSerializer(many=True)
    active_assignments = serializers.IntegerField()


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
    band_label = serializers.SerializerMethodField()

    def get_band_label(self, obj: EvaluationResult) -> str | None:
        band = obj.snapshot.get("band") if isinstance(obj.snapshot, dict) else None
        return band.get("label") if isinstance(band, dict) else None

    class Meta:
        model = EvaluationResult
        fields = [
            "id",
            "evaluation",
            "sequence",
            "total",
            "band_label",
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


_MODEL_PARTS_PERMISSIONS = {
    "create": "evaluation_engine.add_evaluationmodel",
    "update": "evaluation_engine.change_evaluationmodel",
    "partial_update": "evaluation_engine.change_evaluationmodel",
    "list": "evaluation_engine.view_evaluationmodel",
    "retrieve": "evaluation_engine.view_evaluationmodel",
}


class ScaleLevelViewSet(ScopedViewSet):
    """Discrete levels of a draft model's scale; frozen once the model is published."""

    module_code = MODULE
    queryset = ScaleLevel.objects.all()
    serializer_class = ScaleLevelSerializer
    filter_fields = ("model",)
    action_permissions = _MODEL_PARTS_PERMISSIONS


class ResultBandViewSet(ScopedViewSet):
    """Qualitative bands of a draft model; frozen once the model is published."""

    module_code = MODULE
    queryset = ResultBand.objects.all()
    serializer_class = ResultBandSerializer
    filter_fields = ("model",)
    action_permissions = _MODEL_PARTS_PERMISSIONS


class AssignmentViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = EvaluatorAssignment.objects.select_related(
        "evaluation__subject_unit", "evaluator", "criterion"
    )
    serializer_class = AssignmentSerializer
    unit_field = "evaluation__subject_unit"
    filter_fields = ("evaluation", "evaluator", "is_active")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {
        "create": "evaluation_engine.assign_evaluator",
        "end": "evaluation_engine.assign_evaluator",
        "list": "evaluation_engine.view_evaluation",
        "retrieve": "evaluation_engine.view_evaluation",
    }

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        criterion = d.get("criterion")
        serializer.instance = services.assign_evaluator(
            evaluation_id=d["evaluation"].pk,
            evaluator_id=d["evaluator"].pk,
            criterion_id=criterion.pk if criterion else None,
            actor=self.actor,
        )

    @extend_schema(request=None, responses=AssignmentSerializer)
    @action(detail=True, methods=["post"])
    def end(self, request: Request, pk: str | None = None) -> Response:
        assignment = services.end_assignment(assignment_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(assignment).data)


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
        "progress": "evaluation_engine.view_evaluation",
    }

    @extend_schema(responses=ProgressSerializer)
    @action(detail=True, methods=["get"])
    def progress(self, request: Request, pk: str | None = None) -> Response:
        return Response(selectors.progress(self.get_object()))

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
router.register("levels", ScaleLevelViewSet, basename="evaluation-level")
router.register("bands", ResultBandViewSet, basename="evaluation-band")
router.register("assignments", AssignmentViewSet, basename="evaluation-assignment")
router.register("evaluations", EvaluationViewSet, basename="evaluation")
router.register("scores", ScoreViewSet, basename="evaluation-score")
router.register("results", ResultViewSet, basename="evaluation-result")
urlpatterns = router.urls
