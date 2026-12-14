from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("definitions", views.DefinitionViewSet, basename="master-table-definition")
router.register("columns", views.ColumnViewSet, basename="master-table-column")
router.register("tables", views.SnapshotViewSet, basename="master-table-snapshot")
router.register("views", views.TableViewViewSet, basename="master-table-view")
router.register("charts", views.TableChartViewSet, basename="master-table-chart")
router.register("feeds", views.TableIndicatorFeedViewSet, basename="master-table-feed")
router.register("reports", views.DatasetReportViewSet, basename="master-table-report")
router.register("report-blocks", views.ReportBlockViewSet, basename="master-table-report-block")
router.register("issued-reports", views.IssuedReportViewSet, basename="master-table-issued-report")
urlpatterns = router.urls
