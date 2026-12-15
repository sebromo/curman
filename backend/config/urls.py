from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

urlpatterns = [
    path("api/health/", include("common.urls")),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/auth/", include("apps.identity.urls")),
    path("api/v1/auth/", include("apps.access_control.account_urls")),
    path("api/v1/", include("apps.access_control.urls")),
    path("api/v1/modules/", include("apps.module_registry.urls")),
    path("api/v1/audit/", include("apps.audit.urls")),
    path("api/v1/regulatory/", include("apps.regulatory_framework.urls")),
    path("api/v1/organization/", include("apps.organization.urls")),
    path("api/v1/evidence/", include("apps.evidence.urls")),
    path("api/v1/evaluation/", include("apps.evaluation_engine.urls")),
    path("api/v1/curriculum/", include("apps.curriculum.urls")),
    path("api/v1/learning-outcomes/", include("apps.learning_outcomes.urls")),
    path("api/v1/improvement-plans/", include("apps.improvement_plans.urls")),
    path("api/v1/quality/", include("apps.quality_processes.urls")),
    path("api/v1/indicators/", include("apps.indicators.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/governance/", include("apps.governance.urls")),
    path("api/v1/master-tables/", include("apps.master_tables.urls")),
    path("api/v1/workspace/", include("apps.workspace.urls")),
]

# The Django admin is a development tool only. Its login bypasses the API's lockout and
# throttles, so production does not install or route it (superusers use manage.py instead).
if "django.contrib.admin" in settings.INSTALLED_APPS:
    from django.contrib import admin

    urlpatterns.append(path("admin/", admin.site.urls))
