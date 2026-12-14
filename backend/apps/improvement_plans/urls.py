from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet
from apps.access_control.services import scope_q
from apps.audit import services as audit

from . import effectiveness, selectors, services
from .models import (
    EffectivenessEvaluation,
    ImprovementAction,
    ImprovementObjective,
    ImprovementPlan,
    OutcomeMeasurement,
    ProgressRecord,
)

MODULE = "improvement_plans"


class PlanSerializer(serializers.ModelSerializer[ImprovementPlan]):
    class Meta:
        model = ImprovementPlan
        fields = [
            "id",
            "title",
            "description",
            "objectives",
            "expected_outcomes",
            "origin",
            "origin_reference",
            "responsible_unit",
            "responsible_person",
            "committee",
            "start_date",
            "end_date",
            "status",
            "verification_required",
            "created_at",
        ]
        read_only_fields = ["status", "created_at"]


class ActionSerializer(serializers.ModelSerializer[ImprovementAction]):
    class Meta:
        model = ImprovementAction
        fields = [
            "id",
            "plan",
            "description",
            "responsible_person",
            "deadline",
            "priority",
            "progress",
            "status",
            "verified_by",
            "verified_at",
            "observations",
            "objective",
            "start_date",
            "resources",
            "budget",
            "expected_deliverable",
            "deliverable_status",
            "deliverable_version",
            "deliverable_notes",
        ]
        read_only_fields = [
            "progress",
            "status",
            "verified_by",
            "verified_at",
            "deliverable_status",
            "deliverable_version",
            "deliverable_notes",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        plan = attrs.get("plan", getattr(self.instance, "plan", None))
        objective = attrs.get("objective")
        if objective is not None and plan is not None and objective.plan_id != plan.pk:
            raise serializers.ValidationError(
                {"objective": "The objective belongs to another plan."}
            )
        return attrs

    def create(self, validated_data: dict[str, Any]) -> ImprovementAction:
        if str(validated_data.get("expected_deliverable", "")).strip():
            validated_data["deliverable_status"] = "pending"
        return super().create(validated_data)


class ProgressSerializer(serializers.Serializer[None]):
    progress = serializers.IntegerField(min_value=0, max_value=100)
    note = serializers.CharField(allow_blank=True, default="")


class ActionVerifySerializer(serializers.Serializer[None]):
    observations = serializers.CharField(allow_blank=True, default="")


class HistorySerializer(serializers.ModelSerializer[ProgressRecord]):
    class Meta:
        model = ProgressRecord
        fields = ["id", "action", "progress", "note", "recorded_by", "recorded_at"]


class UnitActionSummarySerializer(serializers.Serializer[None]):
    unit = serializers.CharField()
    total = serializers.IntegerField()
    verified = serializers.IntegerField()
    overdue = serializers.IntegerField()


class ActionSummarySerializer(serializers.Serializer[None]):
    total = serializers.IntegerField()
    by_status = serializers.DictField(
        child=serializers.IntegerField(), help_text="Number of actions per status code present."
    )
    overdue = serializers.IntegerField()
    completion_rate = serializers.FloatField(help_text="Share of verified actions, 0 to 1.")
    by_unit = UnitActionSummarySerializer(many=True)


class DeliverableSerializer(serializers.Serializer[None]):
    version = serializers.IntegerField()
    notes = serializers.CharField(allow_blank=True, default="")


class DeliverableReviewSerializer(serializers.Serializer[None]):
    accept = serializers.BooleanField()
    notes = serializers.CharField(allow_blank=True, default="")


class ObjectiveDetailSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    description = serializers.CharField()
    direction = serializers.CharField()
    baseline = serializers.CharField(allow_null=True)
    target = serializers.CharField(allow_null=True)
    latest = serializers.CharField(allow_null=True)
    latest_on = serializers.DateField(allow_null=True)
    target_reached = serializers.BooleanField(allow_null=True)
    effectiveness = serializers.CharField()


class ExecutionSerializer(serializers.Serializer[None]):
    actions = serializers.IntegerField()
    by_status = serializers.DictField(child=serializers.IntegerField())
    verified = serializers.IntegerField()
    verified_percent = serializers.FloatField(allow_null=True)
    overdue = serializers.IntegerField()


class DeliverablesSerializer(serializers.Serializer[None]):
    expected = serializers.IntegerField()
    by_status = serializers.DictField(child=serializers.IntegerField())
    accepted = serializers.IntegerField()


class EffectivenessSummarySerializer(serializers.Serializer[None]):
    objectives = serializers.IntegerField()
    by_judgment = serializers.DictField(child=serializers.IntegerField())
    evaluated = serializers.IntegerField()
    objectives_detail = ObjectiveDetailSerializer(many=True)


class PlanDimensionsSerializer(serializers.Serializer[None]):
    execution = ExecutionSerializer()
    deliverables = DeliverablesSerializer()
    effectiveness = EffectivenessSummarySerializer()


class ObjectiveSerializer(serializers.ModelSerializer[ImprovementObjective]):
    class Meta:
        model = ImprovementObjective
        fields = [
            "id",
            "plan",
            "description",
            "source_finding",
            "expected_outcome",
            "indicator",
            "unit_of_measure",
            "direction",
            "baseline_value",
            "baseline_date",
            "baseline_description",
            "target_value",
            "target_date",
            "follow_up_frequency",
            "effectiveness",
            "replaces",
            "position",
            "created_at",
        ]
        read_only_fields = ["effectiveness", "created_at"]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["plan"].read_only = True
            fields["replaces"].read_only = True
        return fields


class MeasurementSerializer(serializers.ModelSerializer[OutcomeMeasurement]):
    recorded_by_username = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = OutcomeMeasurement
        fields = [
            "id",
            "objective",
            "measured_on",
            "value",
            "qualitative_result",
            "evidence_version",
            "notes",
            "recorded_by_username",
            "recorded_at",
        ]
        read_only_fields = ["recorded_by_username", "recorded_at"]


class EffectivenessEvaluationSerializer(serializers.ModelSerializer[EffectivenessEvaluation]):
    evaluator_username = serializers.CharField(source="evaluator.username", read_only=True)

    class Meta:
        model = EffectivenessEvaluation
        fields = [
            "id",
            "objective",
            "evaluated_on",
            "methodology",
            "analysis",
            "unintended_consequences",
            "sustainability",
            "judgment",
            "decision",
            "status",
            "evaluator_username",
            "approved_at",
            "created_at",
        ]
        read_only_fields = ["status", "evaluator_username", "approved_at", "created_at"]


class ObjectiveViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = ImprovementObjective.objects.select_related("plan__responsible_unit")
    serializer_class = ObjectiveSerializer
    unit_field = "plan__responsible_unit"
    filter_fields = ("plan", "effectiveness")
    search_fields = ("description",)

    def perform_create(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        plan = data.pop("plan")
        replaces = data.pop("replaces", None)
        serializer.instance = effectiveness.add_objective(
            plan_id=plan.pk,
            data=data,
            replaces_id=replaces.pk if replaces else None,
            actor=self.actor,
        )

    def perform_update(self, serializer: Any) -> None:
        serializer.instance = effectiveness.update_objective(
            objective_id=serializer.instance.pk,
            data=dict(serializer.validated_data),
            actor=self.actor,
        )


class MeasurementViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = OutcomeMeasurement.objects.select_related(
        "objective__plan__responsible_unit", "recorded_by"
    )
    serializer_class = MeasurementSerializer
    unit_field = "objective__plan__responsible_unit"
    filter_fields = ("objective", "objective__plan")
    http_method_names = ["get", "post", "head", "options"]

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        version = d.get("evidence_version")
        serializer.instance = effectiveness.record_measurement(
            objective_id=d["objective"].pk,
            measured_on=d["measured_on"],
            value=d.get("value"),
            qualitative_result=d.get("qualitative_result", ""),
            notes=d.get("notes", ""),
            evidence_version_id=version.pk if version else None,
            actor=self.actor,
        )


class EvaluationViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = EffectivenessEvaluation.objects.select_related(
        "objective__plan__responsible_unit", "evaluator"
    )
    serializer_class = EffectivenessEvaluationSerializer
    unit_field = "objective__plan__responsible_unit"
    filter_fields = ("objective", "objective__plan", "status", "judgment")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"approve": effectiveness.PERM_APPROVE}

    def perform_create(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        objective = data.pop("objective")
        serializer.instance = effectiveness.evaluate(
            objective_id=objective.pk, data=data, actor=self.actor
        )

    @extend_schema(request=None, responses=EffectivenessEvaluationSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: str | None = None) -> Response:
        done = effectiveness.approve_evaluation(
            evaluation_id=self.get_object().pk, actor=self.actor
        )
        return Response(self.get_serializer(done).data)


class PlanViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = ImprovementPlan.objects.select_related("responsible_unit")
    serializer_class = PlanSerializer
    unit_field = "responsible_unit"
    search_fields = ("title", "description")
    filter_fields = ("status", "origin", "responsible_unit")
    action_permissions = {
        "activate": "improvement_plans.change_improvementplan",
        "close": "improvement_plans.change_improvementplan",
        "dimensions": "improvement_plans.view_improvementplan",
    }

    @extend_schema(request=None, responses=PlanDimensionsSerializer)
    @action(detail=True, methods=["get"])
    def dimensions(self, request: Request, pk: str | None = None) -> Response:
        """Execution, deliverables and effectiveness, reported separately."""
        return Response(effectiveness.plan_dimensions(self.get_object()))

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        plan = serializer.save(created_by=self.request.user)
        audit.record(actor=self.actor, action="create", entity=plan, changes=audit.snapshot(plan))

    @extend_schema(request=None, responses=PlanSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request: Request, pk: str | None = None) -> Response:
        plan = services.activate_plan(plan_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(plan).data)

    @extend_schema(request=None, responses=PlanSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: str | None = None) -> Response:
        plan = services.close_plan(plan_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(plan).data)


class ActionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = ImprovementAction.objects.select_related("plan__responsible_unit")
    serializer_class = ActionSerializer
    unit_field = "plan__responsible_unit"
    search_fields = ("description",)
    filter_fields = ("plan", "status", "priority", "responsible_person")
    action_permissions = {
        "progress": "improvement_plans.change_improvementaction",
        "verify": "improvement_plans.verify_improvementaction",
        "summary": "improvement_plans.view_improvementaction",
        "history": "improvement_plans.view_improvementaction",
        "deliverable": "improvement_plans.change_improvementaction",
        "review_deliverable": "improvement_plans.verify_improvementaction",
    }

    @extend_schema(request=DeliverableSerializer, responses=ActionSerializer)
    @action(detail=True, methods=["post"])
    def deliverable(self, request: Request, pk: str | None = None) -> Response:
        body = DeliverableSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        done = effectiveness.submit_deliverable(
            action_id=self.get_object().pk,
            version_id=body.validated_data["version"],
            notes=body.validated_data["notes"],
            actor=self.actor,
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=DeliverableReviewSerializer, responses=ActionSerializer)
    @action(detail=True, methods=["post"], url_path="review-deliverable")
    def review_deliverable(self, request: Request, pk: str | None = None) -> Response:
        body = DeliverableReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        done = effectiveness.review_deliverable(
            action_id=self.get_object().pk,
            accept=body.validated_data["accept"],
            notes=body.validated_data["notes"],
            actor=self.actor,
        )
        return Response(self.get_serializer(done).data)

    def filter_queryset(self, qs: Any) -> Any:
        qs = super().filter_queryset(qs)
        if self.action == "list" and self.request.query_params.get("overdue") == "true":
            qs = selectors.overdue(qs)
        return qs

    @extend_schema(request=ProgressSerializer, responses=ActionSerializer)
    @action(detail=True, methods=["post"])
    def progress(self, request: Request, pk: str | None = None) -> Response:
        data = ProgressSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        done = services.record_progress(
            action_id=self.get_object().pk,
            progress=data.validated_data["progress"],
            note=data.validated_data["note"],
            actor=self.actor,
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=ActionVerifySerializer, responses=ActionSerializer)
    @action(detail=True, methods=["post"])
    def verify(self, request: Request, pk: str | None = None) -> Response:
        data = ActionVerifySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        done = services.verify_action(
            action_id=self.get_object().pk,
            observations=data.validated_data["observations"],
            actor=self.actor,
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=None, responses=HistorySerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def history(self, request: Request, pk: str | None = None) -> Response:
        records = self.get_object().history.all()
        return Response(HistorySerializer(records, many=True).data)

    @extend_schema(request=None, responses=ActionSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        qs = ImprovementAction.objects.all()
        q = scope_q(
            request.user, "improvement_plans.view_improvementaction", "plan__responsible_unit__path"
        )
        if q is not None:
            qs = qs.filter(q)
        return Response({**selectors.summary(qs), "by_unit": selectors.by_unit(qs)})


class HistoryViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = ProgressRecord.objects.select_related("action__plan__responsible_unit")
    serializer_class = HistorySerializer
    unit_field = "action__plan__responsible_unit"
    filter_fields = ("action",)


router = DefaultRouter()
router.register("plans", PlanViewSet, basename="improvement-plan")
router.register("actions", ActionViewSet, basename="improvement-action")
router.register("history", HistoryViewSet, basename="improvement-history")
router.register("objectives", ObjectiveViewSet, basename="improvement-objective")
router.register("measurements", MeasurementViewSet, basename="improvement-measurement")
router.register("evaluations", EvaluationViewSet, basename="improvement-evaluation")
urlpatterns = router.urls
