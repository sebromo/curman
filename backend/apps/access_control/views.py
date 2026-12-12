from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.models import User
from apps.identity.serializers import UserSerializer
from apps.module_registry.selectors import modules_status

from . import services
from .drf import ScopedViewSet
from .models import Role, RoleAssignment
from .serializers import ContextSerializer, RoleAssignmentSerializer, RoleSerializer


class ContextView(APIView):
    """Everything the SPA needs to build module- and permission-aware navigation."""

    @extend_schema(responses=ContextSerializer)
    def get(self, request: Request) -> Response:
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        return Response(
            {
                "user": UserSerializer(user).data,
                "is_superuser": user.is_superuser,
                "permissions": [] if user.is_superuser else services.permission_codenames(user),
                "modules": modules_status(),
            }
        )


class RoleViewSet(ScopedViewSet):
    module_code = "access_control"
    queryset = Role.objects.prefetch_related("permissions__content_type")
    serializer_class = RoleSerializer
    search_fields = ("name", "code")

    # save_role() checks scope, escalation and audits; skip the generic audit of ScopedViewSet.
    def perform_create(self, serializer: Any) -> None:
        serializer.save()

    def perform_update(self, serializer: Any) -> None:
        serializer.save()


class RoleAssignmentViewSet(ScopedViewSet):
    module_code = "access_control"
    queryset = RoleAssignment.objects.select_related("scope_unit")
    serializer_class = RoleAssignmentSerializer
    unit_field = "scope_unit"
    filter_fields = ("user", "role", "is_active")
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"revoke": "access_control.change_roleassignment"}

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        scope = d.get("scope_unit")
        serializer.instance = services.assign_role(
            user_id=d["user"].pk,
            role_id=d["role"].pk,
            scope_unit_id=scope.pk if scope else None,
            start_date=d.get("start_date"),
            end_date=d.get("end_date"),
            actor=self.actor,
        )

    @extend_schema(request=None, responses=RoleAssignmentSerializer)
    @action(detail=True, methods=["post"])
    def revoke(self, request: Request, pk: str | None = None) -> Response:
        assignment = self.get_object()
        revoked = services.revoke_assignment(assignment_id=assignment.pk, actor=self.actor)
        return Response(self.get_serializer(revoked).data)
