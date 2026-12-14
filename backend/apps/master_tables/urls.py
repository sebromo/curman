from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("definitions", views.DefinitionViewSet, basename="master-table-definition")
router.register("columns", views.ColumnViewSet, basename="master-table-column")
router.register("tables", views.SnapshotViewSet, basename="master-table-snapshot")
router.register("views", views.TableViewViewSet, basename="master-table-view")
urlpatterns = router.urls
