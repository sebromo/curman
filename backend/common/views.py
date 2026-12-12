from django.db import connection, transaction
from django.utils.decorators import method_decorator
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

_STATUS_RESPONSE = inline_serializer("HealthStatus", {"status": serializers.CharField()})


@method_decorator(transaction.non_atomic_requests, name="dispatch")
class _HealthView(APIView):
    authentication_classes: list[type] = []
    permission_classes = [AllowAny]


class LivenessView(_HealthView):
    @extend_schema(responses=_STATUS_RESPONSE)
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class ReadinessView(_HealthView):
    @extend_schema(responses={200: _STATUS_RESPONSE, 503: _STATUS_RESPONSE})
    def get(self, request: Request) -> Response:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            return Response(
                {"status": "database_unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        return Response({"status": "ok"})
