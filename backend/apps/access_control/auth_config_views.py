"""Administration > Authentication (ADR 0005): the operator's API for identity providers.

Every endpoint is for active superusers only. Changes also need a recent password confirmation
(`confirm/`). Client secrets are accepted but never returned: responses only say whether one is
set and since when."""

import datetime
from typing import Any

from django.db.models import Q
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditRecord
from apps.identity.models import User

from . import auth_config, oidc, secret_store
from .models import IdentityProvider, ProviderCheck, ProviderCheckKind, TokenAuthMethod


class IsOperator(BasePermission):
    message = "Only a superuser can manage the authentication settings."

    def has_permission(self, request: Request, view: Any) -> bool:
        return auth_config.is_operator(request.user)


def _operator(request: Request) -> User:
    user = request.user
    assert isinstance(user, User)  # noqa: S101
    return user


# --- Serializers ---------------------------------------------------------------------------------


class AuthCheckResultSerializer(serializers.Serializer[None]):
    check = serializers.CharField()
    outcome = serializers.ChoiceField(choices=["ok", "warn", "fail"])
    detail = serializers.CharField(allow_blank=True)


class AuthProviderSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    configured_in = serializers.ChoiceField(choices=[oidc.ENVIRONMENT, oidc.DATABASE])
    enabled = serializers.BooleanField()
    issuer = serializers.CharField()
    discovery_url = serializers.CharField(allow_blank=True)
    client_id = serializers.CharField()
    token_auth_method = serializers.ChoiceField(choices=TokenAuthMethod.choices)
    scopes = serializers.CharField()
    audience = serializers.CharField(allow_blank=True)
    allowed_domains = serializers.ListField(child=serializers.CharField())
    allow_superuser = serializers.BooleanField()
    secret_set = serializers.BooleanField(help_text="Whether a client secret is set (never shown).")
    secret_set_at = serializers.DateTimeField(allow_null=True)
    validated_at = serializers.DateTimeField(
        allow_null=True, help_text="Last successful discovery test of the current settings."
    )
    sign_in_tested_at = serializers.DateTimeField(
        allow_null=True, help_text="Last successful test sign-in of the current settings."
    )
    linked_identities = serializers.IntegerField(help_text="Active identities bound through it.")
    redirect_uri = serializers.CharField(help_text="Register this callback URI at the provider.")
    updated_at = serializers.DateTimeField(allow_null=True)
    updated_by = serializers.CharField(allow_blank=True)


class AuthProviderInputSerializer(serializers.Serializer[None]):
    """Fields to set; omitted fields keep their value. Validation happens in the service."""

    code = serializers.CharField(
        required=False, allow_blank=True, help_text="Only when creating; fixed afterwards."
    )
    name = serializers.CharField(required=False, allow_blank=True)
    issuer = serializers.CharField(required=False, allow_blank=True)
    discovery_url = serializers.CharField(required=False, allow_blank=True)
    client_id = serializers.CharField(required=False, allow_blank=True)
    client_secret = serializers.CharField(
        required=False,
        allow_blank=True,
        write_only=True,
        trim_whitespace=False,
        help_text="Write-only. Empty or omitted keeps the stored secret.",
    )
    token_auth_method = serializers.ChoiceField(choices=TokenAuthMethod.choices, required=False)
    scopes = serializers.CharField(required=False, allow_blank=True)
    audience = serializers.CharField(required=False, allow_blank=True)
    allowed_domains = serializers.ListField(child=serializers.CharField(), required=False)
    allow_superuser = serializers.BooleanField(required=False)


class AuthProviderCheckSerializer(serializers.ModelSerializer[ProviderCheck]):
    run_by = serializers.CharField(source="run_by.username", read_only=True)
    results = AuthCheckResultSerializer(many=True)

    class Meta:
        model = ProviderCheck
        fields = ["id", "kind", "ok", "results", "run_at", "run_by"]


class AuthProviderChangeSerializer(serializers.ModelSerializer[AuditRecord]):
    changes = serializers.DictField()

    class Meta:
        model = AuditRecord
        fields = ["id", "timestamp", "actor_username", "action", "changes"]


class AuthConfigStatusSerializer(serializers.Serializer[None]):
    confirmed_until = serializers.DateTimeField(
        allow_null=True, help_text="Until when changes are unlocked by the password confirmation."
    )
    secrets_key_configured = serializers.BooleanField()
    local_sign_in = serializers.BooleanField(
        help_text="Always true: password sign-in cannot be switched off (break-glass access)."
    )


class AuthConfigConfirmSerializer(serializers.Serializer[None]):
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class AuthProviderTestResultSerializer(serializers.Serializer[None]):
    ok = serializers.BooleanField()
    results = AuthCheckResultSerializer(many=True)


def _when(seconds: float | None) -> datetime.datetime | None:
    if seconds is None:
        return None
    return datetime.datetime.fromtimestamp(seconds, tz=datetime.UTC)


def _represent(provider: oidc.Provider, record: IdentityProvider | None) -> dict[str, Any]:
    last_ok = (
        ProviderCheck.objects.filter(
            provider_code=provider.code, kind=ProviderCheckKind.DISCOVERY, ok=True
        )
        .values_list("run_at", flat=True)
        .first()
    )
    return {
        "code": provider.code,
        "name": provider.name,
        "configured_in": provider.source,
        "enabled": provider.enabled,
        "issuer": provider.issuer,
        "discovery_url": record.discovery_url if record else provider.discovery_url,
        "client_id": provider.client_id,
        "token_auth_method": provider.token_auth_method,
        "scopes": provider.scopes,
        "audience": record.audience if record else provider.audience,
        "allowed_domains": list(provider.allowed_domains),
        "allow_superuser": provider.allow_superuser,
        "secret_set": bool(record.client_secret_encrypted if record else provider.client_secret),
        "secret_set_at": record.secret_set_at if record else None,
        "validated_at": record.validated_at if record else last_ok,
        "sign_in_tested_at": record.sign_in_tested_at if record else None,
        "linked_identities": auth_config.linked_identities(provider.code),
        "redirect_uri": provider.redirect_uri,
        "updated_at": record.updated_at if record else None,
        "updated_by": record.updated_by.username if record else "",
    }


def _one(code: str) -> dict[str, Any]:
    provider = oidc.all_providers().get(code)
    if provider is None:
        raise serializers.ValidationError({"detail": "This provider does not exist."})
    record = (
        None
        if provider.source == oidc.ENVIRONMENT
        else IdentityProvider.objects.select_related("updated_by").get(code=code)
    )
    return _represent(provider, record)


# --- Views ---------------------------------------------------------------------------------------


class AuthConfigStatusView(APIView):
    permission_classes = [IsOperator]

    @extend_schema(responses=AuthConfigStatusSerializer)
    def get(self, request: Request) -> Response:
        return Response(
            {
                "confirmed_until": _when(auth_config.confirmed_until(request._request)),
                "secrets_key_configured": secret_store.is_configured(),
                "local_sign_in": True,
            }
        )


class AuthConfigConfirmView(APIView):
    """The operator types their password again; changes are unlocked for a few minutes."""

    permission_classes = [IsOperator]
    throttle_scope = "auth_config"

    @extend_schema(
        request=AuthConfigConfirmSerializer,
        responses=AuthConfigStatusSerializer,
    )
    def post(self, request: Request) -> Response:
        data = AuthConfigConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        until = auth_config.confirm_password(request._request, data.validated_data["password"])
        return Response(
            {
                "confirmed_until": _when(until),
                "secrets_key_configured": secret_store.is_configured(),
                "local_sign_in": True,
            }
        )


class ProviderListView(APIView):
    permission_classes = [IsOperator]

    @extend_schema(responses=AuthProviderSerializer(many=True))
    def get(self, request: Request) -> Response:
        records = {r.code: r for r in IdentityProvider.objects.select_related("updated_by").all()}
        return Response([_represent(p, records.get(p.code)) for p in oidc.all_providers().values()])

    @extend_schema(request=AuthProviderInputSerializer, responses={201: AuthProviderSerializer})
    def post(self, request: Request) -> Response:
        data = AuthProviderInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        provider = auth_config.create_provider(request._request, dict(data.validated_data))
        return Response(_one(provider.code), status=status.HTTP_201_CREATED)


class ProviderDetailView(APIView):
    permission_classes = [IsOperator]

    @extend_schema(responses=AuthProviderSerializer)
    def get(self, request: Request, code: str) -> Response:
        return Response(_one(code))

    @extend_schema(request=AuthProviderInputSerializer, responses=AuthProviderSerializer)
    def patch(self, request: Request, code: str) -> Response:
        data = AuthProviderInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        auth_config.update_provider(request._request, code, dict(data.validated_data))
        return Response(_one(code))

    @extend_schema(responses={204: None})
    def delete(self, request: Request, code: str) -> Response:
        auth_config.delete_provider(request._request, code)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProviderEnableView(APIView):
    permission_classes = [IsOperator]
    enabled = True

    @extend_schema(request=None, responses=AuthProviderSerializer)
    def post(self, request: Request, code: str) -> Response:
        auth_config.set_enabled(request._request, code, self.enabled)
        return Response(_one(code))


class ProviderDisableView(ProviderEnableView):
    enabled = False


class ProviderTestView(APIView):
    """Discovery, keys and callback checks (fetched fresh from the provider)."""

    permission_classes = [IsOperator]
    throttle_scope = "auth_config"

    @extend_schema(request=None, responses=AuthProviderTestResultSerializer)
    def post(self, request: Request, code: str) -> Response:
        ok, results = auth_config.run_discovery_test(_operator(request), code)
        return Response({"ok": ok, "results": results})


class ProviderTestSignInView(APIView):
    """Starts a test sign-in with the provider: the browser goes there and comes back to the
    callback, which validates the tokens and records the outcome without signing anyone in."""

    permission_classes = [IsOperator]
    throttle_scope = "auth_config"

    @extend_schema(
        request=None,
        responses=inline_serializer(
            "AuthProviderTestSignIn", {"redirect_url": serializers.URLField()}
        ),
    )
    def post(self, request: Request, code: str) -> Response:
        auth_config.require_confirmation(request._request)
        try:
            provider = oidc.get_provider(code, include_disabled=True)
            url = oidc.begin(
                request._request,
                provider,
                intent="test",
                next_path="/administration/authentication",
                user_id=_operator(request).pk,
            )
        except oidc.OIDCError as exc:
            return Response({"detail": exc.code}, status=400)
        return Response({"redirect_url": url})


class ProviderChecksView(APIView):
    """The provider's most recent tests, newest first."""

    permission_classes = [IsOperator]

    @extend_schema(responses=AuthProviderCheckSerializer(many=True))
    def get(self, request: Request, code: str) -> Response:
        checks = ProviderCheck.objects.filter(provider_code=code).select_related("run_by")[:20]
        return Response(AuthProviderCheckSerializer(checks, many=True).data)


class ProviderHistoryView(APIView):
    """Configuration changes and tests of the provider from the audit trail, newest first."""

    permission_classes = [IsOperator]

    @extend_schema(responses=AuthProviderChangeSerializer(many=True))
    def get(self, request: Request, code: str) -> Response:
        record = IdentityProvider.objects.filter(code=code).first()
        match = Q(entity_label=code)
        if record is not None:
            match |= Q(entity_id=str(record.pk))
        records = AuditRecord.objects.filter(
            match, entity_type="access_control.identityprovider"
        ).order_by("-timestamp", "-id")[:50]
        return Response(AuthProviderChangeSerializer(records, many=True).data)


def finish_test_sign_in(
    request: Request,
    provider: oidc.Provider,
    user_id: int | None,
    claims: dict[str, Any] | None,
    reason: str = "",
) -> str:
    """Records the outcome of a test sign-in for the operator who started it; returns the
    result for the frontend: ok, or the reason it failed."""
    current = request.user
    if not auth_config.is_operator(current) or current.pk != user_id:
        raise oidc.OIDCError("expired")
    assert isinstance(current, User)  # noqa: S101
    ok = auth_config.record_sign_in_test(current, provider, claims, reason)
    return "ok" if ok else (reason or "failed")
