"""Base DRF viewsets: module state, role permissions, organizational scope, filtering and audit."""

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q, QuerySet
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.audit import services as audit
from apps.identity.models import User
from apps.module_registry.selectors import is_enabled
from apps.organization.models import OrganizationalUnit

from .services import has_permission, scope_q

_ACTION_SUFFIX = {
    "list": "view",
    "retrieve": "view",
    "create": "add",
    "update": "change",
    "partial_update": "change",
    "destroy": "delete",
}


def _resolve(obj: Any, path: str) -> Any:
    for part in path.split("__"):
        if obj is None:
            return None
        obj = obj.get(part) if isinstance(obj, dict) else getattr(obj, part, None)
    return obj


def convert_errors(exc: DjangoValidationError) -> serializers.ValidationError:
    return serializers.ValidationError(
        exc.message_dict if hasattr(exc, "error_dict") else exc.messages
    )


class ModuleScopedPermission(BasePermission):
    def has_permission(self, request: Request, view: Any) -> bool:
        if not request.user.is_authenticated:
            return False
        code = getattr(view, "module_code", None)
        if code and not is_enabled(code):
            return False
        needed = view.required_permission()
        return needed is not None and has_permission(request.user, needed)

    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        needed = view.required_permission()
        return needed is not None and has_permission(request.user, needed, view.object_unit(obj))


class ScopedBase(viewsets.GenericViewSet[Any]):
    """Subclass and set `queryset`, `serializer_class`, `module_code`.

    `unit_field`: path (with "__") from a row to its organizational unit; "self" when the model is
    the unit itself; None for unscoped resources. `action_permissions` maps custom actions to
    full permission codenames.
    """

    permission_classes = [ModuleScopedPermission]
    module_code: str = ""
    unit_field: str | None = None
    search_fields: tuple[str, ...] = ()
    filter_fields: tuple[str, ...] = ()
    action_permissions: dict[str, str] = {}

    @property
    def actor(self) -> User:
        user = self.request.user
        assert isinstance(user, User)  # noqa: S101
        return user

    def required_permission(self) -> str | None:
        action = getattr(self, "action", None)
        if action in self.action_permissions:
            return self.action_permissions[action]
        suffix = _ACTION_SUFFIX.get(action or "")
        if suffix is None:
            return None
        meta = self.queryset.model._meta  # type: ignore[union-attr]
        return f"{meta.app_label}.{suffix}_{meta.model_name}"

    def scope_lookup(self) -> str | None:
        if self.unit_field is None:
            return None
        return "path" if self.unit_field == "self" else f"{self.unit_field}__path"

    def object_unit(self, obj: Any) -> OrganizationalUnit | None:
        if self.unit_field is None:
            return None
        return obj if self.unit_field == "self" else _resolve(obj, self.unit_field)  # type: ignore[no-any-return]

    def check_scope_for_data(self, data: dict[str, Any]) -> None:
        """Creating/moving a row into a unit requires the permission over that unit."""
        if self.unit_field in (None, "self"):
            return
        needed = self.required_permission()
        unit = _resolve(data, self.unit_field or "")
        if needed and unit is not None and not has_permission(self.request.user, needed, unit):
            raise PermissionDenied

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        lookup, needed = self.scope_lookup(), self.required_permission()
        if lookup and needed:
            q = scope_q(self.request.user, needed, lookup)
            if q is not None:
                qs = qs.filter(q)
        return self.apply_filters(qs)

    def apply_filters(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        params = self.request.query_params
        if self.action != "list":
            return qs
        try:
            for name in self.filter_fields:
                if name in params and params[name] != "":
                    value: Any = params[name]
                    if value in ("true", "false"):
                        value = value == "true"
                    qs = qs.filter(**{name: value})
            term = params.get("search", "").strip()
            if term and self.search_fields:
                q = Q()
                for field in self.search_fields:
                    q |= Q(**{f"{field}__icontains": term})
                qs = qs.filter(q)
        except ValueError, DjangoValidationError:
            return qs.none()
        return qs


class ScopedReadOnlyViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, ScopedBase):
    pass


class ScopedViewSet(
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    ScopedBase,
):
    """Create/read/update with audit. Deletion is not exposed: records are deactivated."""

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        try:
            instance = serializer.save()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        audit.record(
            actor=self.actor,
            action="create",
            entity=instance,
            changes=audit.snapshot(instance),
        )

    def perform_update(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        before = audit.snapshot(serializer.instance)
        try:
            instance = serializer.save()
        except DjangoValidationError as exc:
            raise convert_errors(exc) from exc
        audit.record(
            actor=self.actor,
            action="update",
            entity=instance,
            changes=audit.diff(before, audit.snapshot(instance)),
        )
