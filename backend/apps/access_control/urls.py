from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .account_views import AccountViewSet
from .people_views import PeopleViewSet
from .views import ContextView, RoleAssignmentViewSet, RoleViewSet

router = DefaultRouter()
router.register("roles", RoleViewSet, basename="role")
router.register("users", AccountViewSet, basename="user")
router.register("people", PeopleViewSet, basename="person-account")
router.register("assignments", RoleAssignmentViewSet, basename="role-assignment")

urlpatterns = [
    path("context/", ContextView.as_view(), name="context"),
    path("", include(router.urls)),
]
