"""OpenID Connect endpoints (see `oidc`). The browser navigates to `login/` and comes back to
`callback/`; both answer with redirects. Errors never reveal whether an identity or account
exists: the user lands on the sign-in page (or the account page, when linking) with a short
reason code."""

from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.identity.middleware import mark_authenticated
from apps.identity.models import User

from . import accounts, oidc
from .account_serializers import TokenSerializer
from .auth_config_views import finish_test_sign_in
from .drf import convert_errors

BACKEND = "apps.access_control.backends.AccountBackend"


class OIDCProviderSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    name = serializers.CharField()
    domains = serializers.ListField(
        child=serializers.CharField(),
        help_text="E-mail domains this provider serves (configuration, used to suggest it).",
    )


class OIDCRedirectSerializer(serializers.Serializer[None]):
    redirect_url = serializers.URLField()


def _to_frontend(path: str, **params: str) -> HttpResponseRedirect:
    query = f"?{urlencode(params)}" if params else ""
    return HttpResponseRedirect(f"{settings.PUBLIC_ORIGIN}{path}{query}")


class OIDCProvidersView(APIView):
    """Public: the identity providers offered on the sign-in page (no configuration details)."""

    permission_classes = [AllowAny]

    @extend_schema(responses=OIDCProviderSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(
            [
                {"code": p.code, "name": p.name, "domains": list(p.allowed_domains)}
                for p in oidc.providers().values()
            ]
        )


class OIDCLoginView(APIView):
    """Starts signing in with a provider: redirects the browser to it."""

    permission_classes = [AllowAny]
    throttle_scope = "login"

    @extend_schema(
        parameters=[OpenApiParameter("next", OpenApiTypes.STR, required=False)],
        responses={302: None},
    )
    def get(self, request: Request, code: str) -> HttpResponseRedirect:
        try:
            provider = oidc.get_provider(code)
            url = oidc.begin(
                request._request,
                provider,
                intent="login",
                next_path=request.query_params.get("next", "/"),
            )
        except oidc.OIDCError as exc:
            return _to_frontend("/login", oidc_error=exc.code)
        return HttpResponseRedirect(url)


class OIDCLinkView(APIView):
    """The signed-in owner of an account starts binding an identity at the provider to it."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=OIDCRedirectSerializer)
    def post(self, request: Request, code: str) -> Response:
        user = request.user
        assert isinstance(user, User)  # noqa: S101
        try:
            provider = oidc.get_provider(code)
            url = oidc.begin(
                request._request,
                provider,
                intent="link",
                next_path="/account",
                user_id=user.pk,
            )
        except oidc.OIDCError as exc:
            return Response({"detail": exc.code}, status=400)
        return Response({"redirect_url": url})


@method_decorator(csrf_protect, name="dispatch")
class OIDCActivateView(APIView):
    """The recipient of an activation link activates the account by signing in with a provider
    instead of choosing a password. The token is checked now and kept only as a hash."""

    permission_classes = [AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=TokenSerializer, responses=OIDCRedirectSerializer)
    def post(self, request: Request, code: str) -> Response:
        data = TokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        token = data.validated_data["token"]
        try:
            accounts.check_activation(token)
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        try:
            provider = oidc.get_provider(code)
            url = oidc.begin(
                request._request,
                provider,
                intent="activate",
                next_path="/",
                activation_hash=accounts.activation_hash(token),
            )
        except oidc.OIDCError as exc:
            return Response({"detail": exc.code}, status=400)
        return Response({"redirect_url": url})


class OIDCCallbackView(APIView):
    """Where the provider sends the browser back. Validates everything, then signs the user in
    with an ordinary CurMan session (new session key) or completes the binding."""

    permission_classes = [AllowAny]
    throttle_scope = "login"

    @extend_schema(
        parameters=[
            OpenApiParameter("code", OpenApiTypes.STR, required=False),
            OpenApiParameter("state", OpenApiTypes.STR, required=False),
            OpenApiParameter("error", OpenApiTypes.STR, required=False),
        ],
        responses={302: None},
    )
    def get(self, request: Request, code: str) -> HttpResponseRedirect:
        params: dict[str, Any] = {k: str(v) for k, v in request.query_params.items()}
        flow = request.session.get(oidc.SESSION_KEY)
        if isinstance(flow, dict) and flow.get("intent") == "test":
            return self._test(request, code, params, flow.get("user_id"))
        intent = "login"
        try:
            provider = oidc.get_provider(code)
            done = oidc.complete(request._request, provider, params)
            intent = done.intent
            if done.intent == "test":
                raise oidc.OIDCError("expired")
            if done.intent == "link":
                current = request.user
                if not isinstance(current, User) or current.pk != done.user_id:
                    raise oidc.OIDCError("expired")
                oidc.link_signed_in(provider, current, done.claims)
                return _to_frontend("/account", oidc_linked=provider.code)
            if done.intent == "activate" and done.activation_hash:
                user = oidc.activate(provider, done.activation_hash, done.claims)
            else:
                user = oidc.resolve_login(provider, done.claims)
            if not accounts.can_sign_in(user):
                raise oidc.OIDCError("denied")
            login(request._request, user, backend=BACKEND)
            mark_authenticated(request._request)
            return _to_frontend(done.next_path)
        except oidc.OIDCError as exc:
            return _to_frontend("/account" if intent == "link" else "/login", oidc_error=exc.code)

    def _test(
        self, request: Request, code: str, params: dict[str, Any], user_id: int | None
    ) -> HttpResponseRedirect:
        """An operator's test sign-in (may target a disabled provider): validates everything a
        real sign-in would, records the outcome, and signs nobody in."""
        target = "/administration/authentication"
        try:
            provider = oidc.get_provider(code, include_disabled=True)
        except oidc.OIDCError as exc:
            request.session.pop(oidc.SESSION_KEY, None)
            return _to_frontend(target, test_provider=code, test_result=exc.code)
        try:
            done = oidc.complete(request._request, provider, params)
            claims: dict[str, Any] | None = done.claims
            reason = ""
        except oidc.OIDCError as exc:
            claims, reason = None, exc.code
        try:
            result = finish_test_sign_in(request, provider, user_id, claims, reason)
        except oidc.OIDCError as exc:
            result = exc.code
        return _to_frontend(target, test_provider=code, test_result=result)
