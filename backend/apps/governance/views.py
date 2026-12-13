from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet, convert_errors

from . import services
from .models import (
    AgendaItem,
    Attendance,
    AttendanceStatus,
    Commitment,
    CommitmentStatus,
    Meeting,
    MeetingDecision,
    MeetingStatus,
)

MODULE = "governance"
UNIT = "committee__responsible_unit"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class AgendaItemSerializer(serializers.ModelSerializer[AgendaItem]):
    requirement_code = serializers.CharField(
        source="requirement.code", read_only=True, default=None, allow_null=True
    )

    class Meta:
        model = AgendaItem
        fields = [
            "id",
            "position",
            "title",
            "description",
            "requirement",
            "requirement_code",
            "presenter",
            "discussion",
        ]


class AttendanceSerializer(serializers.ModelSerializer[Attendance]):
    person_label = serializers.CharField(source="person.__str__", read_only=True)

    class Meta:
        model = Attendance
        fields = ["id", "person", "person_label", "status", "role"]


class DecisionSerializer(serializers.ModelSerializer[MeetingDecision]):
    target_type_label = serializers.CharField(write_only=True, required=False, allow_blank=True)
    target_ref = serializers.SerializerMethodField()

    class Meta:
        model = MeetingDecision
        fields = [
            "id",
            "agenda_item",
            "kind",
            "text",
            "votes_for",
            "votes_against",
            "abstentions",
            "target_type_label",
            "target_id",
            "target_ref",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def get_target_ref(self, obj: MeetingDecision) -> str | None:
        ct = obj.target_type
        return None if ct is None else f"{ct.app_label}.{ct.model}"


class CommitmentSerializer(serializers.ModelSerializer[Commitment]):
    responsible_label = serializers.CharField(source="responsible.__str__", read_only=True)
    meeting_title = serializers.CharField(source="meeting.title", read_only=True)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Commitment
        fields = [
            "id",
            "meeting",
            "meeting_title",
            "decision",
            "description",
            "responsible",
            "responsible_label",
            "due_date",
            "status",
            "completion_notes",
            "completed_at",
            "activity",
            "is_overdue",
        ]
        read_only_fields = ["meeting", "status", "completion_notes", "completed_at", "activity"]

    def get_is_overdue(self, obj: Commitment) -> bool:
        return (
            obj.status
            in (
                CommitmentStatus.OPEN,
                CommitmentStatus.IN_PROGRESS,
            )
            and obj.due_date < timezone.localdate()
        )


class MeetingSerializer(serializers.ModelSerializer[Meeting]):
    committee_label = serializers.CharField(source="committee.__str__", read_only=True)
    process_label = serializers.CharField(
        source="process.__str__", read_only=True, default=None, allow_null=True
    )
    agenda = AgendaItemSerializer(many=True, read_only=True)
    attendance = AttendanceSerializer(many=True, read_only=True)
    decisions = DecisionSerializer(many=True, read_only=True)
    commitments = CommitmentSerializer(many=True, read_only=True)

    class Meta:
        model = Meeting
        fields = [
            "id",
            "committee",
            "committee_label",
            "process",
            "process_label",
            "title",
            "scheduled_start",
            "scheduled_end",
            "location",
            "status",
            "minutes",
            "minutes_status",
            "minutes_approved_at",
            "cancellation_reason",
            "agenda",
            "attendance",
            "decisions",
            "commitments",
            "created_at",
        ]
        read_only_fields = [
            "status",
            "minutes",
            "minutes_status",
            "minutes_approved_at",
            "cancellation_reason",
            "created_at",
        ]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        if self.instance is not None:
            fields["committee"].read_only = True
            fields["process"].read_only = True
        return fields


class MeetingStatusSerializer(serializers.Serializer[None]):
    status = serializers.ChoiceField(choices=[MeetingStatus.HELD, MeetingStatus.CANCELLED])
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class AttendanceRowSerializer(serializers.Serializer[None]):
    person = serializers.IntegerField()
    status = serializers.ChoiceField(choices=AttendanceStatus.choices)
    role = serializers.CharField(required=False, allow_blank=True, default="")


class MinutesSerializer(serializers.Serializer[None]):
    minutes = serializers.CharField(allow_blank=True)


class CommitmentStatusSerializer(serializers.Serializer[None]):
    status = serializers.ChoiceField(choices=CommitmentStatus.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class MeetingViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = Meeting.objects.select_related(
        "committee__responsible_unit", "process"
    ).prefetch_related(
        "agenda", "attendance__person", "decisions__target_type", "commitments__responsible"
    )
    serializer_class = MeetingSerializer
    unit_field = UNIT
    filter_fields = ("committee", "process", "status", "minutes_status")
    search_fields = ("title", "minutes")
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    action_permissions = {
        "set_status": services.PERM_CHANGE,
        "attendance": services.PERM_CHANGE,
        "agenda_item": services.PERM_CHANGE,
        "minutes": services.PERM_CHANGE,
        "decision": services.PERM_CHANGE,
        "commitment": services.PERM_CHANGE,
        "approve_minutes": services.PERM_APPROVE,
    }

    def perform_create(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.schedule_meeting(
                data=dict(serializer.validated_data), actor=self.actor
            )
        )

    def perform_update(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.update_meeting(
                meeting_id=serializer.instance.pk,
                data=dict(serializer.validated_data),
                actor=self.actor,
            )
        )

    def _fresh(self, pk: int) -> Response:
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @extend_schema(request=MeetingStatusSerializer, responses=MeetingSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request: Request, pk: str | None = None) -> Response:
        body = MeetingStatusSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        meeting = self.get_object()
        _domain(
            lambda: services.set_meeting_status(
                meeting_id=meeting.pk,
                status=body.validated_data["status"],
                reason=body.validated_data["reason"],
                actor=self.actor,
            )
        )
        return self._fresh(meeting.pk)

    @extend_schema(request=AttendanceRowSerializer(many=True), responses=MeetingSerializer)
    @action(detail=True, methods=["post"])
    def attendance(self, request: Request, pk: str | None = None) -> Response:
        body = AttendanceRowSerializer(data=request.data, many=True)
        body.is_valid(raise_exception=True)
        meeting = self.get_object()
        _domain(
            lambda: services.record_attendance(
                meeting_id=meeting.pk, rows=list(body.validated_data), actor=self.actor
            )
        )
        return self._fresh(meeting.pk)

    @extend_schema(request=AgendaItemSerializer, responses={201: AgendaItemSerializer})
    @action(detail=True, methods=["post"], url_path="agenda")
    def agenda_item(self, request: Request, pk: str | None = None) -> Response:
        body = AgendaItemSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        meeting = self.get_object()
        item = _domain(
            lambda: services.add_agenda_item(
                meeting_id=meeting.pk, data=dict(body.validated_data), actor=self.actor
            )
        )
        return Response(AgendaItemSerializer(item).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=MinutesSerializer, responses=MeetingSerializer)
    @action(detail=True, methods=["post"])
    def minutes(self, request: Request, pk: str | None = None) -> Response:
        body = MinutesSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        meeting = self.get_object()
        _domain(
            lambda: services.save_minutes(
                meeting_id=meeting.pk, minutes=body.validated_data["minutes"], actor=self.actor
            )
        )
        return self._fresh(meeting.pk)

    @extend_schema(request=None, responses=MeetingSerializer)
    @action(detail=True, methods=["post"], url_path="approve-minutes")
    def approve_minutes(self, request: Request, pk: str | None = None) -> Response:
        meeting = self.get_object()
        _domain(lambda: services.approve_minutes(meeting_id=meeting.pk, actor=self.actor))
        return self._fresh(meeting.pk)

    @extend_schema(request=DecisionSerializer, responses={201: DecisionSerializer})
    @action(detail=True, methods=["post"])
    def decision(self, request: Request, pk: str | None = None) -> Response:
        body = DecisionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        target_type = data.pop("target_type_label", "")
        target_id = data.pop("target_id", None)
        meeting = self.get_object()
        decision = _domain(
            lambda: services.add_decision(
                meeting_id=meeting.pk,
                data=data,
                target_type=target_type,
                target_id=target_id,
                actor=self.actor,
            )
        )
        return Response(DecisionSerializer(decision).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=CommitmentSerializer, responses={201: CommitmentSerializer})
    @action(detail=True, methods=["post"])
    def commitment(self, request: Request, pk: str | None = None) -> Response:
        body = CommitmentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        meeting = self.get_object()
        item = _domain(
            lambda: services.add_commitment(
                meeting_id=meeting.pk, data=dict(body.validated_data), actor=self.actor
            )
        )
        return Response(CommitmentSerializer(item).data, status=status.HTTP_201_CREATED)


class CommitmentViewSet(ScopedReadOnlyViewSet):
    """Coordinators see the commitments of their scope; responsible people see theirs
    (`?mine=true` lists only those)."""

    module_code = MODULE
    queryset = Commitment.objects.select_related(
        "meeting__committee__responsible_unit", "responsible"
    )
    serializer_class = CommitmentSerializer
    unit_field = "meeting__committee__responsible_unit"
    filter_fields = ("meeting", "status", "responsible", "due_date__lte", "due_date__gte")
    search_fields = ("description",)
    action_permissions = {
        "set_status": "governance.view_commitment",
        "to_activity": "quality_processes.add_processactivity",
    }

    def get_queryset(self) -> Any:
        mine = services.commitments_for(self.actor)
        if self.request.query_params.get("mine") == "true":
            return self.apply_filters(mine.select_related("meeting", "responsible"))
        return super().get_queryset() | self.apply_filters(
            Commitment.objects.filter(pk__in=mine.values("pk"))
        )

    def check_object_permissions(self, request: Request, obj: Any) -> None:
        if self.action in ("retrieve", "set_status") and services._is_responsible(obj, self.actor):
            return
        super().check_object_permissions(request, obj)

    @extend_schema(request=CommitmentStatusSerializer, responses=CommitmentSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request: Request, pk: str | None = None) -> Response:
        body = CommitmentStatusSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        done = _domain(
            lambda: services.set_commitment_status(
                commitment_id=item.pk,
                status=body.validated_data["status"],
                notes=body.validated_data["notes"],
                actor=self.actor,
            )
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(request=None, responses=CommitmentSerializer)
    @action(detail=True, methods=["post"], url_path="to-activity")
    def to_activity(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        done = _domain(
            lambda: services.commitment_to_activity(commitment_id=item.pk, actor=self.actor)
        )
        return Response(self.get_serializer(done).data)
