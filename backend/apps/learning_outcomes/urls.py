from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedViewSet
from apps.access_control.services import has_permission
from apps.audit import services as audit
from apps.curriculum.models import CurriculumVersion

from . import selectors
from .models import ContributionLevel, LearningOutcome, OutcomeAssessment, OutcomeMapping

MODULE = "learning_outcomes"


class LevelSerializer(serializers.ModelSerializer[ContributionLevel]):
    class Meta:
        model = ContributionLevel
        fields = ["id", "code", "name", "name_en", "value", "is_active"]


class OutcomeSerializer(serializers.ModelSerializer[LearningOutcome]):
    class Meta:
        model = LearningOutcome
        fields = [
            "id",
            "curriculum_version",
            "kind",
            "code",
            "description",
            "description_en",
            "course",
            "is_active",
        ]


class MappingSerializer(serializers.ModelSerializer[OutcomeMapping]):
    class Meta:
        model = OutcomeMapping
        fields = ["id", "raa", "rap", "level"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        OutcomeMapping(**attrs).clean()
        return attrs


class AssessmentSerializer(serializers.ModelSerializer[OutcomeAssessment]):
    class Meta:
        model = OutcomeAssessment
        fields = [
            "id",
            "outcome",
            "period",
            "method",
            "result",
            "observations",
            "assessed_by",
            "assessed_at",
        ]
        read_only_fields = ["assessed_by", "assessed_at"]


class LevelViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = ContributionLevel.objects.all()
    serializer_class = LevelSerializer


class OutcomeViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = LearningOutcome.objects.select_related("curriculum_version__program__unit")
    serializer_class = OutcomeSerializer
    unit_field = "curriculum_version__program__unit"
    search_fields = ("code", "description")
    filter_fields = ("curriculum_version", "kind", "course", "is_active")
    action_permissions = {"coverage": "learning_outcomes.view_learningoutcome"}

    @extend_schema(
        parameters=[OpenApiParameter("curriculum_version", int, required=True)],
        responses={200: {"type": "object"}},
    )
    @action(detail=False, methods=["get"])
    def coverage(self, request: Request) -> Response:
        version = (
            CurriculumVersion.objects.select_related("program__unit")
            .filter(pk=request.query_params.get("curriculum_version") or 0)
            .first()
        )
        if version is None:
            return Response({"detail": "curriculum_version is required."}, status=400)
        if not has_permission(
            request.user, "learning_outcomes.view_learningoutcome", version.program.unit
        ):
            return Response(status=403)
        return Response(selectors.coverage(version.pk))


class MappingViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = OutcomeMapping.objects.select_related(
        "raa__curriculum_version__program__unit", "rap", "level"
    )
    serializer_class = MappingSerializer
    unit_field = "raa__curriculum_version__program__unit"
    filter_fields = ("raa", "rap", "raa__curriculum_version")


class AssessmentViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = OutcomeAssessment.objects.select_related(
        "outcome__curriculum_version__program__unit"
    )
    serializer_class = AssessmentSerializer
    unit_field = "outcome__curriculum_version__program__unit"
    filter_fields = ("outcome", "period")

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        obj = serializer.save(assessed_by=self.request.user)
        audit.record(actor=self.actor, action="create", entity=obj, changes=audit.snapshot(obj))


router = DefaultRouter()
router.register("levels", LevelViewSet, basename="contribution-level")
router.register("outcomes", OutcomeViewSet, basename="learning-outcome")
router.register("mappings", MappingViewSet, basename="outcome-mapping")
router.register("assessments", AssessmentViewSet, basename="outcome-assessment")
urlpatterns = router.urls
