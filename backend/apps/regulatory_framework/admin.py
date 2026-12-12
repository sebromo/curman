from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from apps.identity.models import User

from . import services
from .models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    InstrumentRelation,
    RegulatoryFramework,
    RegulatoryInstrument,
    VersionStatus,
)


class OutgoingRelationInline(admin.TabularInline):  # type: ignore[type-arg]
    model = InstrumentRelation
    fk_name = "source"
    extra = 0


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
    inlines = [OutgoingRelationInline]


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
    readonly_fields = ["status", "published_at", "published_by"]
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

    def has_change_permission(self, request: HttpRequest, obj: FrameworkNode | None = None) -> bool:
        if obj is not None and obj.version.status != VersionStatus.DRAFT:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request: HttpRequest, obj: FrameworkNode | None = None) -> bool:
        if obj is not None and obj.version.status != VersionStatus.DRAFT:
            return False
        return super().has_delete_permission(request, obj)
