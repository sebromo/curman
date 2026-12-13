from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from apps.identity.models import User

from . import services
from .models import (
    ApplicabilityRule,
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    ImportBatch,
    InstrumentDocument,
    InstrumentRelation,
    InstrumentSource,
    ProcessType,
    RegulatoryFramework,
    RegulatoryInstrument,
    VerificationEvent,
    VerificationStatus,
    VersionStatus,
)


class OutgoingRelationInline(admin.TabularInline):  # type: ignore[type-arg]
    model = InstrumentRelation
    fk_name = "source"
    extra = 0


class InstrumentSourceInline(admin.TabularInline):  # type: ignore[type-arg]
    model = InstrumentSource
    extra = 0


class InstrumentDocumentInline(admin.TabularInline):  # type: ignore[type-arg]
    """Read-only: copies are uploaded and verified through the API so they are checked,
    hashed and audited."""

    model = InstrumentDocument
    extra = 0
    can_delete = False
    fields = readonly_fields = (
        "original_filename",
        "sha256",
        "access_kind",
        "publisher",
        "accessed_on",
        "uploaded_by",
        "verified_by",
        "verified_at",
    )

    def has_add_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(RegulatoryInstrument)
class RegulatoryInstrumentAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = [
        "__str__",
        "official_name",
        "legal_status",
        "verification_status",
        "effective_from",
    ]
    list_filter = ["issuing_authority", "document_type", "legal_status", "verification_status"]
    search_fields = ["official_name", "number"]
    # Verification changes go through the API/service so they are justified and recorded.
    readonly_fields = ["verification_status"]
    inlines = [InstrumentSourceInline, InstrumentDocumentInline, OutgoingRelationInline]

    def has_change_permission(
        self, request: HttpRequest, obj: RegulatoryInstrument | None = None
    ) -> bool:
        # Validated content is corrected by first returning it to pending (recorded decision).
        if obj is not None and obj.verification_status != VerificationStatus.PENDING_VALIDATION:
            return False
        return super().has_change_permission(request, obj)


class FrameworkNodeTypeInline(admin.TabularInline):  # type: ignore[type-arg]
    model = FrameworkNodeType
    extra = 0


@admin.register(RegulatoryFramework)
class RegulatoryFrameworkAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["code", "name", "domain"]
    list_filter = ["domain"]
    inlines = [FrameworkNodeTypeInline]


@admin.register(FrameworkVersion)
class FrameworkVersionAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["__str__", "status", "verification_status", "effective_from", "published_at"]
    list_filter = ["framework", "status", "verification_status"]
    readonly_fields = ["status", "verification_status", "published_at", "published_by"]
    filter_horizontal = ["instruments"]
    actions = ["submit_for_review", "publish"]

    def get_readonly_fields(
        self, request: HttpRequest, obj: FrameworkVersion | None = None
    ) -> list[str]:
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.is_locked:
            fields += [f.name for f in obj._meta.fields if f.name not in fields]
        return fields

    @admin.action(description=_("Submit selected versions for review"))
    def submit_for_review(self, request: HttpRequest, queryset: QuerySet[FrameworkVersion]) -> None:
        self._run(request, queryset, services.submit_for_review)

    @admin.action(description=_("Publish selected versions"))
    def publish(self, request: HttpRequest, queryset: QuerySet[FrameworkVersion]) -> None:
        self._run(request, queryset, services.publish_version)

    def _run(
        self, request: HttpRequest, queryset: QuerySet[FrameworkVersion], service: object
    ) -> None:
        actor = request.user
        assert isinstance(actor, User)  # noqa: S101
        for version in queryset:
            try:
                service(version_id=version.pk, actor=actor)  # type: ignore[operator]
            except PermissionDenied:
                self.message_user(request, _("You are not allowed to do this."), messages.ERROR)
                return
            except ValidationError as error:
                self.message_user(
                    request, f"{version}: {'; '.join(error.messages)}", messages.ERROR
                )


@admin.register(FrameworkNode)
class FrameworkNodeAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["code", "name", "node_type", "version", "verification_status"]
    list_filter = ["version", "node_type", "verification_status"]
    search_fields = ["code", "name"]
    readonly_fields = ["verification_status"]

    def has_change_permission(self, request: HttpRequest, obj: FrameworkNode | None = None) -> bool:
        if obj is not None and (
            obj.version.status != VersionStatus.DRAFT
            or obj.verification_status != VerificationStatus.PENDING_VALIDATION
        ):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request: HttpRequest, obj: FrameworkNode | None = None) -> bool:
        if obj is not None and obj.version.status != VersionStatus.DRAFT:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(ProcessType)
class ProcessTypeAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["code", "name", "domain", "is_active"]
    list_filter = ["domain", "is_active"]


@admin.register(ApplicabilityRule)
class ApplicabilityRuleAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = [
        "code",
        "process_type",
        "framework_version",
        "subject_kind",
        "applies_from",
        "applies_until",
        "effect",
        "verification_status",
        "is_active",
    ]
    list_filter = ["process_type", "effect", "verification_status", "is_active"]
    search_fields = ["code", "notes"]
    readonly_fields = ["verification_status", "is_active"]

    def get_readonly_fields(
        self, request: HttpRequest, obj: ApplicabilityRule | None = None
    ) -> list[str]:
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.verification_status != VerificationStatus.PENDING_VALIDATION:
            fields += [f.name for f in obj._meta.fields if f.name not in fields]
        return fields

    def has_delete_permission(
        self, request: HttpRequest, obj: ApplicabilityRule | None = None
    ) -> bool:
        return False


class ReadOnlyHistoryAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: object = None) -> bool:
        return False


@admin.register(ImportBatch)
class ImportBatchAdmin(ReadOnlyHistoryAdmin):
    list_display = ["dataset_code", "dataset_version", "status", "imported_by", "imported_at"]
    list_filter = ["dataset_code", "status"]


@admin.register(VerificationEvent)
class VerificationEventAdmin(ReadOnlyHistoryAdmin):
    list_display = ["occurred_at", "from_status", "to_status", "actor"]
    list_filter = ["to_status"]
