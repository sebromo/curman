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

from . import selectors, services
from .models import ImprovementAction, ImprovementPlan, ProgressRecord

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
        ]
        read_only_fields = ["progress", "status", "verified_by", "verified_at"]


class ProgressSerializer(serializers.Serializer[None]):
    progress = serializers.IntegerField(min_value=0, max_value=100)
    note = serializers.CharField(allow_blank=True, default="")


class ActionVerifySerializer(serializers.Serializer[None]):
    observations = serializers.CharField(allow_blank=True, default="")


class HistorySerializer(serializers.ModelSerializer[ProgressRecord]):
    class Meta:
        model = ProgressRecord
        fields = ["id", "action", "progress", "note", "recorded_by", "recorded_at"]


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
    }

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
    }

    def apply_filters(self, qs: Any) -> Any:
        qs = super().apply_filters(qs)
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
    @action(detail=True, methods=["get"])
    def history(self, request: Request, pk: str | None = None) -> Response:
        records = self.get_object().history.all()
        return Response(HistorySerializer(records, many=True).data)

    @extend_schema(request=None, responses={200: {"type": "object"}})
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
urlpatterns = router.urls
