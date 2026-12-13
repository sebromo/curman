from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedViewSet, convert_errors
from apps.organization.models import Person

from . import activity_services as acts
from .models import ActivityComment, ActivityStatus, ProcessActivity

MODULE = "quality_processes"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class ActivityCommentSerializer(serializers.ModelSerializer[ActivityComment]):
    author_username = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = ActivityComment
        fields = ["id", "text", "author_username", "created_at"]
        read_only_fields = ["id", "author_username", "created_at"]


class ProcessActivitySerializer(serializers.ModelSerializer[ProcessActivity]):
    depends_on = serializers.PrimaryKeyRelatedField(
        queryset=ProcessActivity.objects.all(), many=True, required=False
    )
    collaborators = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.all(), many=True, required=False
    )
    process_name = serializers.CharField(source="process.name", read_only=True)
    responsible_label = serializers.CharField(
        source="responsible.__str__", read_only=True, default=None, allow_null=True
    )
    requirement_code = serializers.CharField(
        source="requirement.code", read_only=True, default=None, allow_null=True
    )
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = ProcessActivity
        fields = [
            "id",
            "process",
            "process_name",
            "parent",
            "requirement",
            "requirement_code",
            "kind",
            "title",
            "description",
            "responsible",
            "responsible_label",
            "collaborators",
            "start_date",
            "due_date",
            "priority",
            "status",
            "progress",
            "depends_on",
            "requires_deliverable",
            "deliverable_version",
            "blocked_reason",
            "completion_notes",
            "source_reference",
            "is_overdue",
            "created_at",
            "completed_at",
        ]
        read_only_fields = [
            "status",
            "progress",
            "deliverable_version",
            "blocked_reason",
            "completion_notes",
            "source_reference",
            "created_at",
            "completed_at",
        ]

    def get_is_overdue(self, obj: ProcessActivity) -> bool:
        return (
            obj.status
            in (ActivityStatus.PENDING, ActivityStatus.IN_PROGRESS, ActivityStatus.BLOCKED)
            and obj.due_date is not None
            and obj.due_date < timezone.localdate()
        )

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["process"].read_only = True
        return fields


class ActivityStatusSerializer(serializers.Serializer[None]):
    to_status = serializers.ChoiceField(choices=ActivityStatus.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    progress = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=100)
    deliverable_version = serializers.IntegerField(required=False, allow_null=True)


class CommentRequestSerializer(serializers.Serializer[None]):
    text = serializers.CharField()


class ProcessActivityViewSet(ScopedViewSet):
    """Managers see the activities of their scope; responsible people and collaborators see
    theirs (`?mine=true` lists only those). Dates filter with `due_date__gte`/`due_date__lte`."""

    module_code = MODULE
    queryset = ProcessActivity.objects.select_related(
        "process__responsible_unit", "responsible", "requirement"
    ).prefetch_related("depends_on", "collaborators")
    serializer_class = ProcessActivitySerializer
    unit_field = "process__responsible_unit"
    filter_fields = (
        "process",
        "status",
        "kind",
        "responsible",
        "requirement",
        "parent",
        "due_date__gte",
        "due_date__lte",
    )
    search_fields = ("title", "description")
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    action_permissions = {
        "change_status": acts.PERM_VIEW,
        "comments": acts.PERM_VIEW,
    }

    def get_queryset(self) -> Any:
        mine = acts.assigned_to(self.actor)
        if self.request.query_params.get("mine") == "true":
            return self.apply_filters(
                ProcessActivity.objects.filter(pk__in=mine.values("pk")).select_related(
                    "process__responsible_unit", "responsible", "requirement"
                )
            )
        scoped = super().get_queryset()
        return scoped | self.apply_filters(ProcessActivity.objects.filter(pk__in=mine.values("pk")))

    def check_object_permissions(self, request: Request, obj: Any) -> None:
        if self.action in ("retrieve", "change_status", "comments") and acts.is_involved(
            obj, self.actor
        ):
            return
        super().check_object_permissions(request, obj)

    def perform_create(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        process = data.pop("process")
        deps = data.pop("depends_on", [])
        collaborators = data.pop("collaborators", [])
        serializer.instance = _domain(
            lambda: acts.create_activity(
                process_id=process.pk,
                data=data,
                depends_on=deps,
                collaborators=collaborators,
                actor=self.actor,
            )
        )

    def perform_update(self, serializer: Any) -> None:
        data = dict(serializer.validated_data)
        deps = data.pop("depends_on", None)
        collaborators = data.pop("collaborators", None)
        serializer.instance = _domain(
            lambda: acts.update_activity(
                activity_id=serializer.instance.pk,
                data=data,
                depends_on=deps,
                collaborators=collaborators,
                actor=self.actor,
            )
        )

    @extend_schema(request=ActivityStatusSerializer, responses=ProcessActivitySerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def change_status(self, request: Request, pk: str | None = None) -> Response:
        body = ActivityStatusSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        d = body.validated_data
        item = self.get_object()
        _domain(
            lambda: acts.set_status(
                activity_id=item.pk,
                to_status=d["to_status"],
                notes=d["notes"],
                progress=d.get("progress"),
                deliverable_version_id=d.get("deliverable_version"),
                actor=self.actor,
            )
        )
        return Response(self.get_serializer(ProcessActivity.objects.get(pk=item.pk)).data)

    @extend_schema(methods=["get"], request=None, responses=ActivityCommentSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=CommentRequestSerializer,
        responses={201: ActivityCommentSerializer},
    )
    @action(detail=True, methods=["get", "post"])
    def comments(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        if request.method == "POST":
            body = CommentRequestSerializer(data=request.data)
            body.is_valid(raise_exception=True)
            comment = _domain(
                lambda: acts.add_comment(
                    activity_id=item.pk, text=body.validated_data["text"], actor=self.actor
                )
            )
            return Response(ActivityCommentSerializer(comment).data, status=status.HTTP_201_CREATED)
        rows = item.comments.select_related("author")
        return Response(ActivityCommentSerializer(rows, many=True).data)
