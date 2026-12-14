from typing import Any

from django.conf import settings
from django.contrib.auth import login, update_session_auth_hash
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.middleware import mark_authenticated
from apps.identity.models import User
from apps.identity.serializers import SessionSerializer
from apps.identity.views import session_payload
from apps.organization import selectors as org_selectors

from . import accounts, oidc
from .account_serializers import (
    AccountSerializer,
    AuthOptionsSerializer,
    IdentityLinkSerializer,
    IdentityRevokeSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PasswordSetSerializer,
    StatusChangeSerializer,
    TokenPasswordSerializer,
    TokenSerializer,
)
from .drf import ScopedReadOnlyViewSet, convert_errors
from .models import RoleAssignment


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


@method_decorator(csrf_protect, name="dispatch")
class AcceptInvitationView(APIView):
    """The owner of a pending account activates it by choosing a password, with the single-use
    link e-mailed to them (the token travels in the request body, never in a URL)."""

    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=TokenPasswordSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = TokenPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            accounts.accept_invitation(d["token"], d["new_password"])
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")
class VerifyEmailView(APIView):
    """Confirms a changed e-mail address with the link sent to it."""

    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=TokenSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            accounts.verify_email(serializer.validated_data["token"])
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountViewSet(ScopedReadOnlyViewSet):
    """Account administration over the canonical accounts: status, activation assistance and
    external identities. No creation (accounts are opened from their person) and no editing of
    personal data (it belongs to the person)."""

    module_code = "access_control"
    queryset = User.objects.order_by("username")
    serializer_class = AccountSerializer
    search_fields = ("username", "person__first_name", "person__last_name", "person__email")
    filter_fields = ("account_status", "is_superuser")
    action_permissions = {
        "activate": "identity.change_user",
        "suspend": "identity.change_user",
        "deactivate": "identity.change_user",
        "reactivate": "identity.change_user",
        "set_password": "identity.change_user",
        "resend_activation": "identity.change_user",
        "link_identity": "identity.change_user",
        "revoke_identity": "identity.change_user",
    }

    def get_queryset(self) -> Any:
        # Everything the serializer shows per account, in a fixed number of queries per page.
        qs = (
            super()
            .get_queryset()
            .select_related("person")
            .prefetch_related(
                "external_identities",
                Prefetch(
                    "role_assignments",
                    queryset=RoleAssignment.objects.active().select_related("role", "scope_unit"),
                    to_attr="active_assignments",
                ),
                Prefetch(
                    "activations",
                    queryset=accounts.activation_links().order_by("-created_at"),
                    to_attr="activation_links",
                ),
            )
        )
        if self.action == "list" and self.request.query_params.get("without_person") == "true":
            qs = qs.exclude(pk__in=org_selectors.linked_user_ids())
        return qs

    def _run(self, call: Any) -> Any:
        try:
            return call()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc

    def _fresh(self, pk: int) -> Response:
        return Response(AccountSerializer(User.objects.get(pk=pk)).data)

    def _status(self, request: Request, operation: str) -> Response:
        user = self.get_object()
        data = StatusChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        self._run(
            lambda: accounts.change_status(
                user=user, action=operation, actor=self.actor, reason=data.validated_data["reason"]
            )
        )
        return self._fresh(user.pk)

    @extend_schema(request=StatusChangeSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def activate(self, request: Request, pk: str | None = None) -> Response:
        """Administrative activation of a pending account that already has a credential."""
        return self._status(request, "activate")

    @extend_schema(request=StatusChangeSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def suspend(self, request: Request, pk: str | None = None) -> Response:
        return self._status(request, "suspend")

    @extend_schema(request=StatusChangeSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str | None = None) -> Response:
        return self._status(request, "deactivate")

    @extend_schema(request=StatusChangeSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, pk: str | None = None) -> Response:
        return self._status(request, "reactivate")

    @extend_schema(request=None, responses=AccountSerializer)
    @action(detail=True, methods=["post"], url_path="resend-activation")
    def resend_activation(self, request: Request, pk: str | None = None) -> Response:
        user = self.get_object()
        self._run(lambda: accounts.resend_activation(user=user, actor=self.actor))
        return self._fresh(user.pk)

    @extend_schema(request=PasswordSetSerializer, responses={204: None})
    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request: Request, pk: str | None = None) -> Response:
        serializer = PasswordSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = self.get_object()
        self._run(
            lambda: accounts.admin_set_password(
                user=user, password=serializer.validated_data["new_password"], actor=self.actor
            )
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(request=IdentityLinkSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"], url_path="identities")
    def link_identity(self, request: Request, pk: str | None = None) -> Response:
        """Registers the subject identifier the provider assigned to this person."""
        data = IdentityLinkSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = self.get_object()
        self._run(
            lambda: oidc.admin_link(
                user=user,
                provider_code=data.validated_data["provider"],
                subject=data.validated_data["subject"],
                actor=self.actor,
            )
        )
        return self._fresh(user.pk)

    @extend_schema(request=IdentityRevokeSerializer, responses=AccountSerializer)
    @action(detail=True, methods=["post"], url_path="revoke-identity")
    def revoke_identity(self, request: Request, pk: str | None = None) -> Response:
        data = IdentityRevokeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = self.get_object()
        if not user.external_identities.filter(pk=data.validated_data["identity"]).exists():
            raise NotFound
        self._run(
            lambda: oidc.revoke(identity_id=data.validated_data["identity"], actor=self.actor)
        )
        return self._fresh(user.pk)
