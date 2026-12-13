from typing import Any

from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedViewSet
from apps.access_control.services import has_permission
from apps.curriculum.models import CurriculumVersion

from . import selectors, services
from .models import (
    ContributionLevel,
    LearningOutcome,
    OutcomeAlignment,
    OutcomeAssessment,
    OutcomeMapping,
)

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
            "target",
        ]


class AlignmentSerializer(serializers.ModelSerializer[OutcomeAlignment]):
    outcome_code = serializers.CharField(source="outcome.code", read_only=True)
    node_code = serializers.CharField(source="framework_node.code", read_only=True)
    node_name = serializers.CharField(source="framework_node.name", read_only=True)

    class Meta:
        model = OutcomeAlignment
        fields = [
            "id",
            "outcome",
            "outcome_code",
            "framework_node",
            "node_code",
            "node_name",
            "rationale",
        ]


class CopyOutcomesSerializer(serializers.Serializer[None]):
    from_version = serializers.IntegerField()
    to_version = serializers.IntegerField()


class CopySummarySerializer(serializers.Serializer[None]):
    outcomes = serializers.IntegerField()
    mappings = serializers.IntegerField()
    alignments = serializers.IntegerField()
    skipped = serializers.ListField(child=serializers.CharField())


class CoverageTotalsSerializer(serializers.Serializer[None]):
    raps = serializers.IntegerField()
    raas = serializers.IntegerField()
    mappings = serializers.IntegerField()


class CoverageSerializer(serializers.Serializer[None]):
    matrix = serializers.DictField(child=serializers.DictField(child=serializers.CharField()))
    unmapped_raps = serializers.ListField(child=serializers.CharField())
    unmapped_raas = serializers.ListField(child=serializers.CharField())
    courses_without_raa = serializers.ListField(child=serializers.CharField())
    rap_support = serializers.DictField(child=serializers.IntegerField())
    single_support_raps = serializers.ListField(child=serializers.CharField())
    totals = CoverageTotalsSerializer()


class AssessmentRowSerializer(serializers.Serializer[None]):
    period = serializers.CharField()
    method = serializers.CharField()
    result = serializers.CharField(allow_null=True)
    students_assessed = serializers.IntegerField(allow_null=True)
    students_achieved = serializers.IntegerField(allow_null=True)
    achievement_rate = serializers.FloatField(allow_null=True)


class AchievementRowSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    code = serializers.CharField()
    kind = serializers.CharField()
    course = serializers.CharField(allow_null=True)
    target = serializers.CharField(allow_null=True)
    history = AssessmentRowSerializer(many=True)
    latest = AssessmentRowSerializer(allow_null=True)
    met = serializers.BooleanField(allow_null=True)
    indicative_from_raa = serializers.CharField(allow_null=True)


class AchievementSummarySerializer(serializers.Serializer[None]):
    assessed = serializers.IntegerField()
    not_assessed = serializers.ListField(child=serializers.CharField())
    below_target = serializers.ListField(child=serializers.CharField())
    without_target = serializers.ListField(child=serializers.CharField())


class AchievementSerializer(serializers.Serializer[None]):
    outcomes = AchievementRowSerializer(many=True)
    summary = AchievementSummarySerializer()


class TraceAlignmentSerializer(serializers.Serializer[None]):
    node = serializers.CharField()
    name = serializers.CharField()
    framework = serializers.CharField()
    verification_status = serializers.CharField()


class TraceSupportSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    course = serializers.CharField(allow_null=True)
    course_name = serializers.CharField(allow_null=True)
    level = serializers.CharField()
    alignments = TraceAlignmentSerializer(many=True)
    latest = AssessmentRowSerializer(allow_null=True)
    evidence = serializers.IntegerField()


class TraceRowSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    description = serializers.CharField()
    alignments = TraceAlignmentSerializer(many=True)
    latest = AssessmentRowSerializer(allow_null=True)
    evidence = serializers.IntegerField()
    supporting = TraceSupportSerializer(many=True)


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
            "students_assessed",
            "students_achieved",
            "observations",
            "assessed_by",
            "assessed_at",
        ]
        read_only_fields = ["assessed_by", "assessed_at"]


class LevelViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = ContributionLevel.objects.all()
    serializer_class = LevelSerializer
    filter_fields = ("is_active",)


class OutcomeViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = LearningOutcome.objects.select_related("curriculum_version__program__unit")
    serializer_class = OutcomeSerializer
    unit_field = "curriculum_version__program__unit"
    search_fields = ("code", "description")
    filter_fields = ("curriculum_version", "kind", "course", "is_active")
    action_permissions = {
        "coverage": "learning_outcomes.view_learningoutcome",
        "achievement": "learning_outcomes.view_learningoutcome",
        "traceability": "learning_outcomes.view_learningoutcome",
        "copy": "learning_outcomes.add_learningoutcome",
    }

    def _version(self, request: Request) -> CurriculumVersion:
        version = (
            CurriculumVersion.objects.select_related("program__unit")
            .filter(pk=request.query_params.get("curriculum_version") or 0)
            .first()
        )
        if version is None:
            raise ValidationError({"curriculum_version": _("This parameter is required.")})
        if not has_permission(
            request.user, "learning_outcomes.view_learningoutcome", version.program.unit
        ):
            raise PermissionDenied
        return version

    @extend_schema(
        parameters=[OpenApiParameter("curriculum_version", int, required=True)],
        responses=CoverageSerializer,
    )
    @action(detail=False, methods=["get"])
    def coverage(self, request: Request) -> Response:
        return Response(selectors.coverage(self._version(request).pk))

    @extend_schema(
        parameters=[OpenApiParameter("curriculum_version", int, required=True)],
        responses=AchievementSerializer,
    )
    @action(detail=False, methods=["get"])
    def achievement(self, request: Request) -> Response:
        return Response(selectors.achievement(self._version(request).pk))

    @extend_schema(
        parameters=[OpenApiParameter("curriculum_version", int, required=True)],
        responses=TraceRowSerializer(many=True),
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def traceability(self, request: Request) -> Response:
        return Response(selectors.traceability(self._version(request).pk))

    @extend_schema(request=CopyOutcomesSerializer, responses=CopySummarySerializer)
    @action(detail=False, methods=["post"])
    def copy(self, request: Request) -> Response:
        data = CopyOutcomesSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        summary = services.copy_outcomes(
            source_id=data.validated_data["from_version"],
            target_id=data.validated_data["to_version"],
            actor=self.actor,
        )
        return Response(summary, status=201)


class AlignmentViewSet(ScopedViewSet):
    """Outcome ↔ regulatory node alignments; editable only while the curriculum is a draft."""

    module_code = MODULE
    queryset = OutcomeAlignment.objects.select_related(
        "outcome__curriculum_version__program__unit", "framework_node"
    )
    serializer_class = AlignmentSerializer
    unit_field = "outcome__curriculum_version__program__unit"
    filter_fields = ("outcome", "outcome__curriculum_version", "framework_node")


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
    filter_fields = ("outcome", "period", "outcome__curriculum_version")

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        serializer.instance = services.record_assessment(
            outcome=d["outcome"],
            period=d["period"],
            method=d["method"],
            result=d.get("result"),
            students_assessed=d.get("students_assessed"),
            students_achieved=d.get("students_achieved"),
            observations=d.get("observations", ""),
            actor=self.actor,
        )


router = DefaultRouter()
router.register("levels", LevelViewSet, basename="contribution-level")
router.register("outcomes", OutcomeViewSet, basename="learning-outcome")
router.register("alignments", AlignmentViewSet, basename="outcome-alignment")
router.register("mappings", MappingViewSet, basename="outcome-mapping")
router.register("assessments", AssessmentViewSet, basename="outcome-assessment")
urlpatterns = router.urls
