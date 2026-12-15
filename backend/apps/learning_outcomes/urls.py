from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedViewSet, convert_errors
from apps.access_control.services import has_permission
from apps.audit import services as audit
from apps.curriculum.models import CurriculumVersion

from . import selectors, services
from .models import (
    AssessmentCriterion,
    AssessmentInstrument,
    AssessmentMethod,
    ContributionLevel,
    CriterionDescriptor,
    LearningContent,
    LearningOutcome,
    LearningUnit,
    MasteryLevel,
    MasteryScale,
    OutcomeAlignment,
    OutcomeAssessment,
    OutcomeMapping,
    PerformanceIndicator,
    validate_same_course,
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
            "scope",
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
    units = serializers.IntegerField()
    indicators = serializers.IntegerField()
    contents = serializers.IntegerField()
    instruments = serializers.IntegerField()
    skipped = serializers.ListField(child=serializers.CharField())


class CoverageTotalsSerializer(serializers.Serializer[None]):
    program_outcomes = serializers.IntegerField()
    course_outcomes = serializers.IntegerField()
    mappings = serializers.IntegerField()
    units = serializers.IntegerField()
    indicators = serializers.IntegerField()
    contents = serializers.IntegerField()


class CoverageSerializer(serializers.Serializer[None]):
    matrix = serializers.DictField(child=serializers.DictField(child=serializers.CharField()))
    unmapped_program_outcomes = serializers.ListField(child=serializers.CharField())
    unmapped_course_outcomes = serializers.ListField(child=serializers.CharField())
    courses_without_outcomes = serializers.ListField(child=serializers.CharField())
    program_outcome_support = serializers.DictField(child=serializers.IntegerField())
    single_support_program_outcomes = serializers.ListField(child=serializers.CharField())
    course_outcomes_without_units = serializers.ListField(child=serializers.CharField())
    units_without_indicators = serializers.ListField(child=serializers.CharField())
    indicators_without_content = serializers.ListField(child=serializers.CharField())
    indicators_without_criteria = serializers.ListField(child=serializers.CharField())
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
    scope = serializers.CharField()
    course = serializers.CharField(allow_null=True)
    target = serializers.CharField(allow_null=True)
    history = AssessmentRowSerializer(many=True)
    latest = AssessmentRowSerializer(allow_null=True)
    met = serializers.BooleanField(allow_null=True)
    indicative_from_courses = serializers.CharField(allow_null=True)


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


class TraceIndicatorSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    statement = serializers.CharField()
    contents = serializers.ListField(child=serializers.CharField())


class TraceUnitSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    indicators = TraceIndicatorSerializer(many=True)


class TraceSupportSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    course = serializers.CharField(allow_null=True)
    course_name = serializers.CharField(allow_null=True)
    level = serializers.CharField()
    alignments = TraceAlignmentSerializer(many=True)
    latest = AssessmentRowSerializer(allow_null=True)
    evidence = serializers.IntegerField()
    units = TraceUnitSerializer(many=True)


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
        fields = ["id", "course_outcome", "program_outcome", "level"]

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
    filter_fields = ("curriculum_version", "scope", "course", "is_active")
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
        "course_outcome__curriculum_version__program__unit", "program_outcome", "level"
    )
    serializer_class = MappingSerializer
    unit_field = "course_outcome__curriculum_version__program__unit"
    filter_fields = (
        "course_outcome",
        "program_outcome",
        "course_outcome__curriculum_version",
    )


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


# --- Course design: units, indicators, content and assessment ---------------------------------


class AssessmentMethodSerializer(serializers.ModelSerializer[AssessmentMethod]):
    class Meta:
        model = AssessmentMethod
        fields = ["id", "code", "name", "name_en", "description", "is_active"]


class MasteryScaleSerializer(serializers.ModelSerializer[MasteryScale]):
    class Meta:
        model = MasteryScale
        fields = ["id", "code", "name", "name_en", "description", "is_active"]


class MasteryLevelSerializer(serializers.ModelSerializer[MasteryLevel]):
    scale_name = serializers.CharField(source="scale.name", read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = MasteryLevel
        fields = [
            "id",
            "scale",
            "scale_name",
            "name",
            "name_en",
            "description",
            "order",
            "value",
            "is_active",
            "display_name",
        ]

    def get_display_name(self, obj: MasteryLevel) -> str:
        return f"{obj.scale.name}: {obj.order}. {obj.name}"


class LearningUnitSerializer(serializers.ModelSerializer[LearningUnit]):
    course_code = serializers.CharField(source="course.code", read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = LearningUnit
        fields = [
            "id",
            "course",
            "course_code",
            "code",
            "name",
            "name_en",
            "description",
            "position",
            "outcomes",
            "display_name",
        ]

    def get_display_name(self, obj: LearningUnit) -> str:
        return f"{obj.code} {obj.name}"

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        course = attrs.get("course") or (self.instance.course if self.instance else None)
        if "outcomes" in attrs and course is not None:
            validate_same_course(course.pk, attrs["outcomes"], "outcomes")
        return attrs


class LearningContentSerializer(serializers.ModelSerializer[LearningContent]):
    class Meta:
        model = LearningContent
        fields = [
            "id",
            "course",
            "title",
            "title_en",
            "description",
            "dimension",
            "position",
        ]


class PerformanceIndicatorSerializer(serializers.ModelSerializer[PerformanceIndicator]):
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = PerformanceIndicator
        fields = [
            "id",
            "unit",
            "unit_code",
            "code",
            "statement",
            "statement_en",
            "position",
            "contents",
            "display_name",
        ]

    def get_display_name(self, obj: PerformanceIndicator) -> str:
        return f"{obj.code} {obj.statement[:80]}"

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        unit = attrs.get("unit") or (self.instance.unit if self.instance else None)
        if "contents" in attrs and unit is not None:
            validate_same_course(unit.course_id, attrs["contents"], "contents")
        return attrs


class AssessmentInstrumentSerializer(serializers.ModelSerializer[AssessmentInstrument]):
    class Meta:
        model = AssessmentInstrument
        fields = [
            "id",
            "course",
            "name",
            "name_en",
            "instrument_type",
            "method",
            "scale",
            "description",
            "position",
        ]


class AssessmentCriterionSerializer(serializers.ModelSerializer[AssessmentCriterion]):
    instrument_name = serializers.CharField(source="instrument.name", read_only=True)
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = AssessmentCriterion
        fields = [
            "id",
            "instrument",
            "instrument_name",
            "statement",
            "statement_en",
            "position",
            "indicators",
            "display_name",
        ]

    def get_display_name(self, obj: AssessmentCriterion) -> str:
        return obj.statement[:80]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instrument = attrs.get("instrument") or (
            self.instance.instrument if self.instance else None
        )
        if "indicators" in attrs and instrument is not None:
            validate_same_course(instrument.course_id, attrs["indicators"], "indicators")
        return attrs


class CriterionDescriptorSerializer(serializers.ModelSerializer[CriterionDescriptor]):
    level_name = serializers.CharField(source="level.name", read_only=True)
    level_order = serializers.IntegerField(source="level.order", read_only=True)

    class Meta:
        model = CriterionDescriptor
        fields = [
            "id",
            "criterion",
            "level",
            "level_name",
            "level_order",
            "description",
            "description_en",
        ]


class CatalogViewSet(ScopedViewSet):
    """Institution-wide catalogs: no organizational scope, deactivated instead of deleted."""

    module_code = MODULE
    filter_fields: tuple[str, ...] = ("is_active",)


class MethodViewSet(CatalogViewSet):
    queryset = AssessmentMethod.objects.all()
    serializer_class = AssessmentMethodSerializer
    search_fields = ("code", "name")


class ScaleViewSet(CatalogViewSet):
    queryset = MasteryScale.objects.all()
    serializer_class = MasteryScaleSerializer
    search_fields = ("code", "name")


class MasteryLevelViewSet(CatalogViewSet):
    queryset = MasteryLevel.objects.select_related("scale")
    serializer_class = MasteryLevelSerializer
    filter_fields = ("scale", "is_active")


class DesignViewSet(mixins.DestroyModelMixin, ScopedViewSet):
    """Course design records. Editable (and removable) only while the curriculum is a draft;
    removing one needs the same permission as changing it, because both edit the design.
    """

    module_code = MODULE

    def required_permission(self) -> str | None:
        if self.action == "destroy":
            meta = self.queryset.model._meta  # type: ignore[union-attr]
            return f"{meta.app_label}.change_{meta.model_name}"
        return super().required_permission()

    def perform_destroy(self, instance: Any) -> None:
        snapshot = audit.snapshot(instance)
        try:
            instance.delete()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        except ProtectedError as exc:
            raise ValidationError(
                _("Other records depend on this one; remove or move them first.")
            ) from exc
        audit.record(actor=self.actor, action="delete", entity=instance, changes=snapshot)


class UnitViewSet(DesignViewSet):
    queryset = LearningUnit.objects.select_related(
        "course__version__program__unit"
    ).prefetch_related("outcomes")
    serializer_class = LearningUnitSerializer
    unit_field = "course__version__program__unit"
    search_fields = ("code", "name")
    filter_fields = ("course", "course__version")


class ContentViewSet(DesignViewSet):
    queryset = LearningContent.objects.select_related("course__version__program__unit")
    serializer_class = LearningContentSerializer
    unit_field = "course__version__program__unit"
    search_fields = ("title",)
    filter_fields = ("course", "course__version", "dimension")


class IndicatorViewSet(DesignViewSet):
    queryset = PerformanceIndicator.objects.select_related(
        "unit__course__version__program__unit"
    ).prefetch_related("contents")
    serializer_class = PerformanceIndicatorSerializer
    unit_field = "unit__course__version__program__unit"
    search_fields = ("code", "statement")
    filter_fields = ("unit", "unit__course", "unit__course__version")


class InstrumentViewSet(DesignViewSet):
    queryset = AssessmentInstrument.objects.select_related("course__version__program__unit")
    serializer_class = AssessmentInstrumentSerializer
    unit_field = "course__version__program__unit"
    search_fields = ("name",)
    filter_fields = ("course", "course__version", "instrument_type")


class CriterionViewSet(DesignViewSet):
    queryset = AssessmentCriterion.objects.select_related(
        "instrument__course__version__program__unit"
    ).prefetch_related("indicators")
    serializer_class = AssessmentCriterionSerializer
    unit_field = "instrument__course__version__program__unit"
    search_fields = ("statement",)
    filter_fields = ("instrument", "instrument__course")


class DescriptorViewSet(DesignViewSet):
    queryset = CriterionDescriptor.objects.select_related(
        "criterion__instrument__course__version__program__unit", "level"
    )
    serializer_class = CriterionDescriptorSerializer
    unit_field = "criterion__instrument__course__version__program__unit"
    filter_fields = ("criterion", "criterion__instrument", "criterion__instrument__course")


router = DefaultRouter()
router.register("levels", LevelViewSet, basename="contribution-level")
router.register("outcomes", OutcomeViewSet, basename="learning-outcome")
router.register("alignments", AlignmentViewSet, basename="outcome-alignment")
router.register("mappings", MappingViewSet, basename="outcome-mapping")
router.register("assessments", AssessmentViewSet, basename="outcome-assessment")
router.register("units", UnitViewSet, basename="learning-unit")
router.register("performance-indicators", IndicatorViewSet, basename="performance-indicator")
router.register("content", ContentViewSet, basename="learning-content")
router.register("assessment-methods", MethodViewSet, basename="assessment-method")
router.register("mastery-scales", ScaleViewSet, basename="mastery-scale")
router.register("mastery-levels", MasteryLevelViewSet, basename="mastery-level")
router.register("instruments", InstrumentViewSet, basename="assessment-instrument")
router.register("criteria", CriterionViewSet, basename="assessment-criterion")
router.register("descriptors", DescriptorViewSet, basename="criterion-descriptor")
urlpatterns = router.urls
