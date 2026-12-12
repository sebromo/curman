from rest_framework import serializers
from rest_framework.routers import DefaultRouter

from apps.access_control.drf import ScopedReadOnlyViewSet

from .models import AuditRecord


class AuditRecordSerializer(serializers.ModelSerializer[AuditRecord]):
    class Meta:
        model = AuditRecord
        fields = [
            "id",
            "timestamp",
            "actor",
            "actor_username",
            "action",
            "entity_type",
            "entity_id",
            "entity_label",
            "changes",
            "context",
            "request_id",
        ]


class AuditRecordViewSet(ScopedReadOnlyViewSet):
    module_code = "audit"
    queryset = AuditRecord.objects.all()
    serializer_class = AuditRecordSerializer
    search_fields = ("entity_label", "action", "actor_username")
    filter_fields = ("action", "entity_type", "entity_id", "actor")


router = DefaultRouter()
router.register("records", AuditRecordViewSet, basename="audit-record")
urlpatterns = router.urls
