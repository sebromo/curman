from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("items", views.EvidenceItemViewSet, basename="evidence-item")
router.register("versions", views.EvidenceVersionViewSet, basename="evidence-version")
router.register("categories", views.EvidenceCategoryViewSet, basename="evidence-category")
router.register("requests", views.EvidenceRequestViewSet, basename="evidence-request")
router.register("links", views.EvidenceLinkViewSet, basename="evidence-link")
urlpatterns = router.urls
