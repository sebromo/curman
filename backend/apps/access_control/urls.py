from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ContextView, RoleAssignmentViewSet, RoleViewSet

router = DefaultRouter()
router.register("roles", RoleViewSet, basename="role")
router.register("assignments", RoleAssignmentViewSet, basename="role-assignment")

urlpatterns = [
    path("context/", ContextView.as_view(), name="context"),
    path("", include(router.urls)),
]
