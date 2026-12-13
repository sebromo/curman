from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("meetings", views.MeetingViewSet, basename="governance-meeting")
router.register("commitments", views.CommitmentViewSet, basename="governance-commitment")
urlpatterns = router.urls
