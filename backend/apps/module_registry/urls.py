from django.core.exceptions import ValidationError
from django.urls import path
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services


class ModuleSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    name_en = serializers.CharField()
    description = serializers.CharField()
    version = serializers.CharField()
    foundational = serializers.BooleanField()
    enabled = serializers.BooleanField()
    requires = serializers.ListField(child=serializers.CharField())
    dependents = serializers.ListField(child=serializers.CharField())
    view_permission = serializers.CharField()


_STATUS = ModuleSerializer(many=True)


class ModuleListView(APIView):
    @extend_schema(responses=_STATUS)
    def get(self, request: Request) -> Response:
        if not request.user.has_perm("module_registry.view_modulestate"):
            raise PermissionDenied
        return Response(selectors.modules_status())


class _ToggleView(APIView):
    enable = True

    @extend_schema(request=None, responses=_STATUS)
    def post(self, request: Request, code: str) -> Response:
        service = services.enable_module if self.enable else services.disable_module
        try:
            service(code=code, actor=request.user)  # type: ignore[arg-type]
        except ValidationError as exc:
            return Response({"detail": exc.messages[0]}, status=400)
        return Response(selectors.modules_status())


class EnableView(_ToggleView):
    enable = True


class DisableView(_ToggleView):
    enable = False


urlpatterns = [
    path("", ModuleListView.as_view(), name="module-list"),
    path("<slug:code>/enable/", EnableView.as_view(), name="module-enable"),
    path("<slug:code>/disable/", DisableView.as_view(), name="module-disable"),
]
