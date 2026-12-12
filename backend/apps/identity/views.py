from typing import Any

from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import User
from .serializers import LanguageSerializer, LoginSerializer, SessionSerializer, UserSerializer


def _session_payload(user: Any) -> dict[str, Any]:
    if isinstance(user, User) and user.is_authenticated:
        return {"authenticated": True, "user": UserSerializer(user).data}
    return {"authenticated": False, "user": None}


@method_decorator(ensure_csrf_cookie, name="dispatch")
class SessionView(APIView):
    """Current session. Also guarantees the client holds a CSRF cookie."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SessionSerializer)
    def get(self, request: Request) -> Response:
        return Response(_session_payload(request.user))


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: SessionSerializer})
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request, **serializer.validated_data)
        if user is None:
            return Response(
                {"detail": _("The username or password is incorrect.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request._request, user)
        return Response(_session_payload(user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LanguageView(APIView):
    """Persists the authenticated user's interface language across sessions and devices."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=LanguageSerializer, responses=UserSerializer)
    def put(self, request: Request) -> Response:
        serializer = LanguageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        user.preferred_language = serializer.validated_data["preferred_language"]
        user.save(update_fields=["preferred_language"])
        return Response(UserSerializer(user).data)
