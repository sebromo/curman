from django.urls import path

from .account_views import (
    AuthOptionsView,
    LoginView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
)

urlpatterns = [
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
