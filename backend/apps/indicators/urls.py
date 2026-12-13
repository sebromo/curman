from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("definitions", views.IndicatorDefinitionViewSet, basename="indicator-definition")
router.register("imports", views.ObservationImportViewSet, basename="indicator-import")
router.register("observations", views.IndicatorObservationViewSet, basename="indicator-observation")
urlpatterns = router.urls
