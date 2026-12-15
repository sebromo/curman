from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .account_views import AccountViewSet
from .auth_config_views import (
    AuthConfigConfirmView,
    AuthConfigStatusView,
    ProviderChecksView,
    ProviderDetailView,
    ProviderDisableView,
    ProviderEnableView,
    ProviderHistoryView,
    ProviderListView,
    ProviderTestSignInView,
    ProviderTestView,
)
from .people_views import PeopleViewSet
from .views import ContextView, RoleAssignmentViewSet, RoleViewSet

router = DefaultRouter()
router.register("roles", RoleViewSet, basename="role")
router.register("users", AccountViewSet, basename="user")
router.register("people", PeopleViewSet, basename="person-account")
router.register("assignments", RoleAssignmentViewSet, basename="role-assignment")

_provider = "auth-config/providers/<slug:code>/"

urlpatterns = [
    path("context/", ContextView.as_view(), name="context"),
    path("auth-config/", AuthConfigStatusView.as_view(), name="auth-config-status"),
    path("auth-config/confirm/", AuthConfigConfirmView.as_view(), name="auth-config-confirm"),
    path("auth-config/providers/", ProviderListView.as_view(), name="auth-config-providers"),
    path(_provider, ProviderDetailView.as_view(), name="auth-config-provider"),
    path(f"{_provider}enable/", ProviderEnableView.as_view(), name="auth-config-enable"),
    path(f"{_provider}disable/", ProviderDisableView.as_view(), name="auth-config-disable"),
    path(f"{_provider}test/", ProviderTestView.as_view(), name="auth-config-test"),
    path(
        f"{_provider}test-sign-in/",
        ProviderTestSignInView.as_view(),
        name="auth-config-test-sign-in",
    ),
    path(f"{_provider}checks/", ProviderChecksView.as_view(), name="auth-config-checks"),
    path(f"{_provider}history/", ProviderHistoryView.as_view(), name="auth-config-history"),
    path("", include(router.urls)),
]
