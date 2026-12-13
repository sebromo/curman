from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("surveys", views.SurveyViewSet, basename="survey")
router.register("versions", views.VersionViewSet, basename="survey-version")
router.register("questions", views.QuestionViewSet, basename="survey-question")
router.register("sections", views.SectionViewSet, basename="survey-section")
urlpatterns = [
    path("respond/<str:token>/", views.RespondView.as_view(), name="survey-respond"),
    *router.urls,
]
