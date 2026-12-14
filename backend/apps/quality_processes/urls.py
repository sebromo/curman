from rest_framework.routers import DefaultRouter

from . import activity_views, judgment_views, views

router = DefaultRouter()
router.register("processes", views.QualityProcessViewSet, basename="quality-process")
router.register("participants", views.ParticipantViewSet, basename="quality-participant")
router.register("requirements", views.RequirementViewSet, basename="quality-requirement")
router.register("findings", views.FindingViewSet, basename="quality-finding")
router.register("retention-rules", views.RetentionRuleViewSet, basename="quality-retention-rule")
router.register(
    "assessment-assignments",
    judgment_views.AssessmentAssignmentViewSet,
    basename="quality-assessment-assignment",
)
router.register(
    "assessments", judgment_views.IndividualAssessmentViewSet, basename="quality-assessment"
)
router.register(
    "deliberations", judgment_views.DeliberationViewSet, basename="quality-deliberation"
)
router.register("judgments", judgment_views.AcademicJudgmentViewSet, basename="quality-judgment")
router.register("activities", activity_views.ProcessActivityViewSet, basename="quality-activity")
urlpatterns = router.urls
