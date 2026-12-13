from typing import Any

from django.conf import settings
from django.contrib.auth import login, update_session_auth_hash
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.middleware import mark_authenticated
from apps.identity.models import User
from apps.identity.serializers import SessionSerializer
from apps.identity.views import session_payload

from . import accounts
from .account_serializers import (
    AccountSerializer,
    AuthOptionsSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PasswordSetSerializer,
)
from .drf import ScopedViewSet, convert_errors


def _current(request: Request) -> User:
    user = request.user
    assert isinstance(user, User)  # noqa: S101
    return user


class AuthOptionsView(APIView):
    """Public: which account features the deployment offers (no secrets)."""

    permission_classes = [AllowAny]

    @extend_schema(responses=AuthOptionsSerializer)
    def get(self, request: Request) -> Response:
        return Response(
            {
                "password_reset_enabled": settings.PASSWORD_RESET_ENABLED,
                "session_idle_seconds": settings.SESSION_COOKIE_AGE,
                "session_absolute_seconds": settings.SESSION_ABSOLUTE_SECONDS,
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: SessionSerializer})
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = accounts.authenticate_with_lockout(
                request._request, data["username"], data["password"]
            )
        except accounts.AccountLocked:
            return Response(
                {"detail": _("Too many failed attempts. Try again later.")},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if user is None:
            return Response(
                {"detail": _("The username or password is incorrect.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request._request, user)
        mark_authenticated(request._request)
        return Response(session_payload(user))


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = _current(request)
        try:
            accounts.change_password(
                user,
                serializer.validated_data["current_password"],
                serializer.validated_data["new_password"],
            )
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        update_session_auth_hash(request._request, user)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetRequestSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        accounts.request_password_reset(serializer.validated_data["username"])
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            accounts.confirm_password_reset(d["uid"], d["token"], d["new_password"])
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountViewSet(ScopedViewSet):
    """User administration: create, edit, activate/deactivate, set password. No deletion."""

    module_code = "access_control"
    queryset = User.objects.order_by("username")
    serializer_class = AccountSerializer
    search_fields = ("username", "first_name", "last_name", "email")
    filter_fields = ("is_active",)
    action_permissions = {
        "activate": "identity.change_user",
        "deactivate": "identity.change_user",
        "set_password": "identity.change_user",
    }

    # The services authorize (institution scope) and audit.
    def perform_create(self, serializer: Any) -> None:
        try:
            serializer.save()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc

    def perform_update(self, serializer: Any) -> None:
        try:
            serializer.save()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc

    def _toggle(self, active: bool) -> Response:
        try:
            user = accounts.set_active(user=self.get_object(), active=active, actor=self.actor)
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(AccountSerializer(user).data)

    @extend_schema(request=None, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request: Request, pk: str | None = None) -> Response:
        return self._toggle(True)

    @extend_schema(request=None, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        return self._toggle(False)

    @extend_schema(request=PasswordSetSerializer, responses={204: None})
    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request: Request, pk: str | None = None) -> Response:
        serializer = PasswordSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            accounts.admin_set_password(
                user=self.get_object(),
                password=serializer.validated_data["new_password"],
                actor=self.actor,
            )
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)
