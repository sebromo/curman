from django.urls import path

from .views import LanguageView, LogoutView, SessionView

urlpatterns = [
    path("session/", SessionView.as_view(), name="auth-session"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("language/", LanguageView.as_view(), name="auth-language"),
]
