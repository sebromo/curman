from typing import Any

from django.http import FileResponse
from django.utils import timezone
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet
from apps.audit import services as audit

from . import services
from .models import (
    EvidenceCategory,
    EvidenceItem,
    EvidenceLink,
    EvidenceReview,
    EvidenceVersion,
    private_storage,
)

MODULE = "evidence"


class EvidenceCategorySerializer(serializers.ModelSerializer[EvidenceCategory]):
    class Meta:
        model = EvidenceCategory
        fields = ["id", "code", "name", "name_en", "description", "is_active"]


class EvidenceItemSerializer(serializers.ModelSerializer[EvidenceItem]):
    version_count = serializers.IntegerField(source="versions.count", read_only=True)
    category_label = serializers.CharField(
        source="category.name", read_only=True, default=None, allow_null=True
    )
    is_expired = serializers.SerializerMethodField()

    def get_is_expired(self, obj: EvidenceItem) -> bool:
        return obj.valid_until is not None and obj.valid_until < timezone.localdate()

    class Meta:
        model = EvidenceItem
        fields = [
            "id",
            "name",
            "description",
            "document_type",
            "category",
            "category_label",
            "source",
            "period",
            "responsible_unit",
            "responsible_person",
            "confidentiality",
            "valid_from",
            "valid_until",
            "is_active",
            "created_at",
            "version_count",
            "is_expired",
        ]
        read_only_fields = ["created_at"]

    def validate_category(self, value: EvidenceCategory | None) -> EvidenceCategory | None:
        if value is not None and not value.is_active:
            raise serializers.ValidationError(_("This category is no longer in use."))
        return value


class EvidenceVersionSerializer(serializers.ModelSerializer[EvidenceVersion]):
    class Meta:
        model = EvidenceVersion
        fields = [
            "id",
            "item",
            "number",
            "original_filename",
            "content_type",
            "size",
            "sha256",
            "notes",
            "uploaded_by",
            "uploaded_at",
            "verification_status",
            "verified_by",
            "verified_at",
            "review_notes",
        ]


class EvidenceReviewSerializer(serializers.ModelSerializer[EvidenceReview]):
    actor_username = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = EvidenceReview
        fields = ["id", "version", "decision", "notes", "actor_username", "occurred_at"]


class UsageSerializer(serializers.Serializer[None]):
    link_id = serializers.IntegerField()
    version = serializers.IntegerField()
    target_type = serializers.CharField()
    target_id = serializers.IntegerField()
    target_label = serializers.CharField()
    purpose = serializers.CharField()
    linked_by = serializers.CharField()
    linked_at = serializers.DateTimeField()


class UploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField()
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class VersionVerifySerializer(serializers.Serializer[None]):
    approve = serializers.BooleanField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class EvidenceLinkSerializer(serializers.ModelSerializer[EvidenceLink]):
    target_type = serializers.CharField(write_only=True, help_text="app_label.model")
    target_ref = serializers.CharField(source="target_type.model", read_only=True)

    class Meta:
        model = EvidenceLink
        fields = [
            "id",
            "version",
            "target_type",
            "target_ref",
            "target_id",
            "purpose",
            "linked_by",
            "linked_at",
        ]
        read_only_fields = ["linked_by", "linked_at"]


class EvidenceItemViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = EvidenceItem.objects.select_related("responsible_unit")
    serializer_class = EvidenceItemSerializer
    unit_field = "responsible_unit"
    search_fields = ("name", "description", "category__name", "document_type")
    filter_fields = ("responsible_unit", "confidentiality", "is_active", "category")
    action_permissions = {
        "upload": "evidence.add_evidenceversion",
        "usages": "evidence.view_evidenceitem",
    }

    def get_queryset(self) -> Any:
        qs = super().get_queryset()
        if not services._can_see_confidential(self.actor):
            qs = qs.exclude(confidentiality="confidential")
        return qs

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        item = serializer.save(created_by=self.request.user)
        audit.record(actor=self.actor, action="create", entity=item, changes=audit.snapshot(item))

    @extend_schema(
        request={"multipart/form-data": UploadSerializer}, responses=EvidenceVersionSerializer
    )
    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def upload(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        data = UploadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        version = services.add_version(
            item_id=item.pk,
            upload=data.validated_data["file"],
            notes=data.validated_data["notes"],
            actor=self.actor,
        )
        return Response(EvidenceVersionSerializer(version).data, status=201)

    @extend_schema(responses=UsageSerializer(many=True))
    @action(detail=True, methods=["get"])
    def usages(self, request: Request, pk: str | None = None) -> Response:
        return Response(services.usages(self.get_object()))


class EvidenceVersionViewSet(ScopedReadOnlyViewSet):
    module_code = MODULE
    queryset = EvidenceVersion.objects.select_related("item__responsible_unit")
    serializer_class = EvidenceVersionSerializer
    unit_field = "item__responsible_unit"
    filter_fields = ("item", "verification_status")
    action_permissions = {
        "download": "evidence.view_evidenceitem",
        "verify": "evidence.verify_evidenceversion",
        "reviews": "evidence.view_evidenceitem",
    }

    def get_queryset(self) -> Any:
        qs = super().get_queryset()
        if not services._can_see_confidential(self.actor):
            qs = qs.exclude(item__confidentiality="confidential")
        return qs

    @extend_schema(request=VersionVerifySerializer, responses=EvidenceVersionSerializer)
    @action(detail=True, methods=["post"])
    def verify(self, request: Request, pk: str | None = None) -> Response:
        version = self.get_object()
        data = VersionVerifySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        done = services.verify_version(
            version_id=version.pk,
            approve=data.validated_data["approve"],
            notes=data.validated_data["notes"],
            actor=self.actor,
        )
        return Response(self.get_serializer(done).data)

    @extend_schema(responses=EvidenceReviewSerializer(many=True))
    @action(detail=True, methods=["get"])
    def reviews(self, request: Request, pk: str | None = None) -> Response:
        version = self.get_object()
        return Response(
            EvidenceReviewSerializer(version.reviews.select_related("actor"), many=True).data
        )

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    @action(detail=True, methods=["get"])
    def download(self, request: Request, pk: str | None = None) -> FileResponse:
        version = self.get_object()
        if not services.can_access_version(self.actor, version):
            raise PermissionDenied
        audit.record(actor=self.actor, action="evidence.download", entity=version)
        response = FileResponse(
            private_storage().open(version.storage_path, "rb"),
            as_attachment=True,
            filename=version.original_filename,
            content_type=version.content_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class EvidenceLinkViewSet(ScopedViewSet):
    """Links are created through the link service; they are never edited or deleted."""

    module_code = MODULE
    queryset = EvidenceLink.objects.select_related("version__item__responsible_unit")
    serializer_class = EvidenceLinkSerializer
    unit_field = "version__item__responsible_unit"
    filter_fields = (
        "version",
        "version__item",
        "target_id",
        "target_type__app_label",
        "target_type__model",
    )
    http_method_names = ["get", "post", "head", "options"]
    action_permissions = {"create": "evidence.add_evidencelink"}

    def perform_create(self, serializer: Any) -> None:
        d = serializer.validated_data
        serializer.instance = services.link_evidence(
            version_id=d["version"].pk,
            target_type=d["target_type"],
            target_id=d["target_id"],
            purpose=d.get("purpose", ""),
            actor=self.actor,
        )


class EvidenceCategoryViewSet(ScopedViewSet):
    """Categories are institution-wide configuration; deactivate instead of deleting."""

    module_code = MODULE
    queryset = EvidenceCategory.objects.all()
    serializer_class = EvidenceCategorySerializer
    search_fields = ("code", "name")
    filter_fields = ("is_active",)
