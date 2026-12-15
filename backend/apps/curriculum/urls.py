from typing import Any

from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedViewSet
from apps.audit import services as audit

from . import services
from .models import AcademicProgram, Course, CurricularReview, CurriculumVersion

MODULE = "curriculum"


class ProgramSerializer(serializers.ModelSerializer[AcademicProgram]):
    class Meta:
        model = AcademicProgram
        fields = [
            "id",
            "code",
            "name",
            "name_en",
            "level",
            "modality",
            "unit",
            "description",
            "is_active",
        ]


class VersionSerializer(serializers.ModelSerializer[CurriculumVersion]):
    class Meta:
        model = CurriculumVersion
        fields = [
            "id",
            "program",
            "label",
            "description",
            "status",
            "effective_from",
            "supersedes",
            "published_at",
            "published_by",
        ]
        read_only_fields = ["status", "published_at", "published_by"]


class CourseSerializer(serializers.ModelSerializer[Course]):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = [
            "id",
            "version",
            "code",
            "name",
            "name_en",
            "component",
            "term",
            "credits",
            "hours",
            "prerequisites",
            "corequisites",
            "display_name",
        ]

    def get_display_name(self, obj: Course) -> str:
        return f"{obj.code} {obj.name} · {obj.version}"

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        version = attrs.get("version") or (self.instance.version if self.instance else None)
        for p in attrs.get("prerequisites", []):
            if version is not None and p.version_id != version.pk:
                raise serializers.ValidationError(
                    {"prerequisites": _("Prerequisites must belong to the same version.")}
                )
            if self.instance and p.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"prerequisites": _("A course cannot require itself.")}
                )
        for p in attrs.get("corequisites", []):
            if version is not None and p.version_id != version.pk:
                raise serializers.ValidationError(
                    {"corequisites": _("Corequisites must belong to the same version.")}
                )
            if self.instance and p.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"corequisites": _("A course cannot be its own corequisite.")}
                )
        return attrs


class ReviewSerializer(serializers.ModelSerializer[CurricularReview]):
    class Meta:
        model = CurricularReview
        fields = [
            "id",
            "program",
            "version",
            "committee",
            "title",
            "findings",
            "recommendations",
            "decision",
            "status",
            "opened_on",
            "closed_on",
            "created_by",
        ]
        read_only_fields = ["created_by"]


class DraftSerializer(serializers.Serializer[None]):
    version_label = serializers.CharField(max_length=60)


class ProgramViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = AcademicProgram.objects.select_related("unit")
    serializer_class = ProgramSerializer
    unit_field = "unit"
    search_fields = ("name", "code", "name_en")
    filter_fields = ("level", "modality", "unit", "is_active")


class VersionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = CurriculumVersion.objects.select_related("program__unit")
    serializer_class = VersionSerializer
    unit_field = "program__unit"
    filter_fields = ("program", "status")
    action_permissions = {
        "publish": "curriculum.publish_curriculumversion",
        "new_draft": "curriculum.add_curriculumversion",
        "compare": "curriculum.view_curriculumversion",
    }

    @extend_schema(request=None, responses=VersionSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        v = services.publish_version(version_id=self.get_object().pk, actor=self.actor)
        return Response(self.get_serializer(v).data)

    @extend_schema(request=DraftSerializer, responses=VersionSerializer)
    @action(detail=True, methods=["post"], url_path="new-draft")
    def new_draft(self, request: Request, pk: str | None = None) -> Response:
        data = DraftSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = services.new_draft_from(
            version_id=self.get_object().pk,
            label=data.validated_data["version_label"],
            actor=self.actor,
        )
        return Response(self.get_serializer(v).data, status=201)

    @extend_schema(
        request=None,
        responses=inline_serializer(
            "VersionComparison",
            {
                "added": serializers.ListField(child=serializers.CharField()),
                "removed": serializers.ListField(child=serializers.CharField()),
                "changed": serializers.ListField(child=serializers.DictField()),
                "credits": serializers.ListField(child=serializers.IntegerField()),
            },
        ),
    )
    @action(detail=True, methods=["get"])
    def compare(self, request: Request, pk: str | None = None) -> Response:
        """Compares this version with the one it supersedes."""
        new = self.get_object()
        if new.supersedes is None:
            return Response({"detail": _("This version does not supersede another.")}, status=400)
        return Response(services.compare_versions(new.supersedes, new))


class CourseViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Course.objects.select_related("version__program__unit").prefetch_related(
        "prerequisites", "corequisites"
    )
    serializer_class = CourseSerializer
    unit_field = "version__program__unit"
    search_fields = ("code", "name")
    filter_fields = ("version", "version__status", "term", "component")


class ReviewViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = CurricularReview.objects.select_related("program__unit")
    serializer_class = ReviewSerializer
    unit_field = "program__unit"
    search_fields = ("title", "findings")
    filter_fields = ("program", "status")

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        review = serializer.save(created_by=self.request.user)
        audit.record(
            actor=self.actor, action="create", entity=review, changes=audit.snapshot(review)
        )


router = DefaultRouter()
router.register("programs", ProgramViewSet, basename="program")
router.register("versions", VersionViewSet, basename="curriculum-version")
router.register("courses", CourseViewSet, basename="course")
router.register("reviews", ReviewViewSet, basename="curricular-review")
urlpatterns = router.urls
