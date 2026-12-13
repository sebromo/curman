from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.models import User
from apps.module_registry.selectors import is_enabled

from . import selectors


class WorkItemSerializer(serializers.Serializer[None]):
    kind = serializers.CharField()
    id = serializers.IntegerField(allow_null=True)
    title = serializers.CharField()
    detail = serializers.CharField()
    status = serializers.CharField()
    due_date = serializers.DateField(allow_null=True)
    overdue = serializers.BooleanField()
    link = serializers.CharField()


class WorkCountsSerializer(serializers.Serializer[None]):
    todo = serializers.IntegerField()
    overdue = serializers.IntegerField()
    awaiting_my_review = serializers.IntegerField()
    upcoming = serializers.IntegerField()
    unread_notifications = serializers.IntegerField()
    open_evidence_requests_in_scope = serializers.IntegerField()


class WorkSummarySerializer(serializers.Serializer[None]):
    linked_person = serializers.BooleanField()
    counts = WorkCountsSerializer()
    todo = WorkItemSerializer(many=True)
    awaiting_review = WorkItemSerializer(many=True)
    upcoming = WorkItemSerializer(many=True)
    overdue = WorkItemSerializer(many=True)


class MyWorkView(APIView):
    """Everything waiting for the signed-in user. Items come only from records the user is
    responsible for or may review, so no extra data is exposed."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=WorkSummarySerializer)
    def get(self, request: Request) -> Response:
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        if not is_enabled("workspace"):
            return Response(status=403)
        return Response(selectors.work_items(user))
