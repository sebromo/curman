from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("unit-types", views.UnitTypeViewSet, basename="unit-type")
router.register("units", views.OrganizationalUnitViewSet, basename="unit")
router.register("reorganizations", views.UnitReorganizationViewSet, basename="reorganization")
router.register("people", views.PersonViewSet, basename="person")
router.register("appointments", views.AppointmentViewSet, basename="appointment")
router.register("committees", views.CommitteeViewSet, basename="committee")
router.register("memberships", views.CommitteeMembershipViewSet, basename="membership")
router.register("periods", views.AcademicPeriodViewSet, basename="academic-period")
router.register("user-links", views.UserPersonLinkViewSet, basename="user-link")

urlpatterns = [
    path("institution/", views.InstitutionProfileView.as_view(), name="institution-profile"),
    path("setup-status/", views.SetupStatusView.as_view(), name="setup-status"),
    path("institution/logo/", views.InstitutionLogoView.as_view(), name="institution-logo"),
    *router.urls,
]
