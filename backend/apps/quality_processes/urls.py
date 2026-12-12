from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("processes", views.QualityProcessViewSet, basename="quality-process")
router.register("participants", views.ParticipantViewSet, basename="quality-participant")
router.register("requirements", views.RequirementViewSet, basename="quality-requirement")
router.register("findings", views.FindingViewSet, basename="quality-finding")
urlpatterns = router.urls
