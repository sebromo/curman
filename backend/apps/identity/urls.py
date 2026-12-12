from django.urls import path

from .views import LanguageView, LoginView, LogoutView, SessionView

urlpatterns = [
    path("session/", SessionView.as_view(), name="auth-session"),
    path("login/", LoginView.as_view(), name="auth-login"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("language/", LanguageView.as_view(), name="auth-language"),
]
