"""Each user reads and manages only their own notifications."""

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.identity.models import User

from . import services
from .models import Notification, NotificationKind, NotificationPreference


class NotificationSerializer(serializers.ModelSerializer[Notification]):
    class Meta:
        model = Notification
        fields = [
            "id",
            "kind",
            "title",
            "body",
            "link",
            "entity_type",
            "entity_id",
            "created_at",
            "read_at",
            "email_status",
        ]
        read_only_fields = fields


class MarkReadSerializer(serializers.Serializer[None]):
    ids = serializers.ListField(child=serializers.IntegerField(), required=False, allow_null=True)


class CountSerializer(serializers.Serializer[None]):
    count = serializers.IntegerField()


class PreferenceSerializer(serializers.ModelSerializer[NotificationPreference]):
    class Meta:
        model = NotificationPreference
        fields = ["kind", "in_app", "email"]


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Notification]):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer

    @property
    def user(self) -> User:
        user = self.request.user
        assert isinstance(user, User)  # noqa: S101
        return user

    def get_queryset(self) -> Any:
        qs = Notification.objects.filter(recipient=self.user)
        if self.request.query_params.get("unread") == "true":
            qs = qs.filter(read_at__isnull=True)
        return qs

    @extend_schema(responses=CountSerializer)
    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request: Request) -> Response:
        return Response({"count": services.unread_count(self.user)})

    @extend_schema(request=MarkReadSerializer, responses=CountSerializer)
    @action(detail=False, methods=["post"], url_path="mark-read")
    def mark_read(self, request: Request) -> Response:
        body = MarkReadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        count = services.mark_read(user=self.user, ids=body.validated_data.get("ids"))
        return Response({"count": count})

    @extend_schema(methods=["get"], request=None, responses=PreferenceSerializer(many=True))
    @extend_schema(
        methods=["put"],
        request=PreferenceSerializer(many=True),
        responses=PreferenceSerializer(many=True),
    )
    @action(detail=False, methods=["get", "put"])
    def preferences(self, request: Request) -> Response:
        if request.method == "PUT":
            body = PreferenceSerializer(data=request.data, many=True)
            body.is_valid(raise_exception=True)
            for row in body.validated_data:
                services.set_preference(
                    user=self.user, kind=row["kind"], in_app=row["in_app"], email=row["email"]
                )
        stored = {p.kind: p for p in NotificationPreference.objects.filter(user=self.user)}
        rows = [
            stored.get(kind) or NotificationPreference(user=self.user, kind=kind)
            for kind in NotificationKind.values
        ]
        return Response(PreferenceSerializer(rows, many=True).data)
