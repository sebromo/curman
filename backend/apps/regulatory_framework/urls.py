from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("instruments", views.InstrumentViewSet, basename="regulatory-instrument")
router.register("documents", views.InstrumentDocumentViewSet, basename="instrument-document")
router.register("frameworks", views.FrameworkViewSet, basename="regulatory-framework")
router.register("versions", views.VersionViewSet, basename="framework-version")
router.register("nodes", views.NodeViewSet, basename="framework-node")
router.register("process-types", views.ProcessTypeViewSet, basename="process-type")
router.register("rules", views.RuleViewSet, basename="applicability-rule")
router.register("resolutions", views.ResolutionRecordViewSet, basename="resolution-record")
router.register("imports", views.ImportBatchViewSet, basename="regulatory-import")
router.register(
    "verification-events", views.VerificationEventViewSet, basename="verification-event"
)
urlpatterns = router.urls
