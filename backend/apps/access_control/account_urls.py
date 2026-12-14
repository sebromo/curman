from django.urls import path

from .account_views import (
    AcceptInvitationView,
    AuthOptionsView,
    LoginView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    VerifyEmailView,
)
from .oidc_views import (
    OIDCActivateView,
    OIDCCallbackView,
    OIDCLinkView,
    OIDCLoginView,
    OIDCProvidersView,
)

urlpatterns = [
    path("invitation/accept/", AcceptInvitationView.as_view(), name="auth-invitation-accept"),
    path("email/verify/", VerifyEmailView.as_view(), name="auth-email-verify"),
    path("oidc/providers/", OIDCProvidersView.as_view(), name="auth-oidc-providers"),
    path("oidc/<slug:code>/login/", OIDCLoginView.as_view(), name="auth-oidc-login"),
    path("oidc/<slug:code>/link/", OIDCLinkView.as_view(), name="auth-oidc-link"),
    path("oidc/<slug:code>/activate/", OIDCActivateView.as_view(), name="auth-oidc-activate"),
    path("oidc/<slug:code>/callback/", OIDCCallbackView.as_view(), name="auth-oidc-callback"),
    path("options/", AuthOptionsView.as_view(), name="auth-options"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("password/", PasswordChangeView.as_view(), name="auth-password"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
]
