"""List filtering for the scoped viewsets: DRF's own search and ordering, plus exact-match fields.

Every backend acts only on the `list` action, so a search or ordering parameter never hides a
record from `retrieve` or a custom action.
"""

from collections.abc import Mapping
from typing import Any

from django.core.exceptions import FieldDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models
from django.db.models import QuerySet
from rest_framework import filters
from rest_framework.request import Request


def _is_list(view: Any) -> bool:
    return getattr(view, "action", None) == "list"


def _is_text(queryset: QuerySet[Any], path: str) -> bool:
    """True when `path` (with "__") ends at a text column or text annotation of the queryset."""
    first, *rest = path.split("__")
    annotation = queryset.query.annotations.get(first)
    if annotation is not None:
        return not rest and isinstance(
            annotation.output_field, (models.CharField, models.TextField)
        )
    model = queryset.model
    for part in [first, *rest]:
        try:
            field = model._meta.get_field(part)
        except FieldDoesNotExist:
            return False
        if field.is_relation:
            model = field.related_model
            continue
        return isinstance(field, (models.CharField, models.TextField))
    return False


class ListSearchFilter(filters.SearchFilter):
    """`?search=` over the view's `search_fields`: case- and accent-insensitive ("evaluacion"
    finds "Evaluación"), every word must match. Accents are folded by PostgreSQL's `unaccent`
    on both the column and the search term (`django.contrib.postgres`)."""

    def construct_search(self, field_name: str, queryset: QuerySet[Any]) -> str:
        lookup: str = super().construct_search(field_name, queryset)
        path, _sep, last = lookup.rpartition("__")
        if last == "icontains" and _is_text(queryset, path):
            return f"{path}__unaccent__icontains"
        return lookup

    def get_schema_operation_parameters(self, view: Any) -> list[dict[str, Any]]:
        return super().get_schema_operation_parameters(view) if _is_list(view) else []

    def filter_queryset(self, request: Request, queryset: QuerySet[Any], view: Any) -> Any:
        if not _is_list(view):
            return queryset
        return super().filter_queryset(request, queryset, view)


class ListOrderingFilter(filters.OrderingFilter):
    """`?ordering=field,-other`, named as the fields appear in the API response.

    Without an explicit `ordering_fields` on the view, the sortable fields are the serializer's
    readable fields whose source is a plain column of the model or of a model it points to
    (`requirement_code` from `requirement.code`), never a relation id, JSON or computed value.
    Sorting therefore never exposes a value the API does not already return. The primary key
    is always added last so pagination is stable.
    """

    _UNSORTABLE = (models.JSONField, models.BinaryField, models.FileField)

    @classmethod
    def _sortable(cls, model: type[models.Model], path: str) -> bool:
        """A plain column, reached through forward one-to-one/many-to-one relations only."""
        *hops, last = path.split("__")
        for hop in hops:
            try:
                relation = model._meta.get_field(hop)
            except FieldDoesNotExist:
                return False
            if not (relation.many_to_one or relation.one_to_one) or not relation.concrete:
                return False
            model = relation.related_model  # type: ignore[assignment]
        try:
            field = model._meta.get_field(last)
        except FieldDoesNotExist:
            return False
        return field.concrete and not field.is_relation and not isinstance(field, cls._UNSORTABLE)

    def sortable_fields(self, queryset: QuerySet[Any], view: Any) -> dict[str, str]:
        """Public name → ORM path."""
        explicit = getattr(view, "ordering_fields", None)
        if explicit is not None:
            return {name: name for name in explicit}
        serializer_class = view.get_serializer_class()
        result: dict[str, str] = {}
        for name, field in serializer_class(context={}).fields.items():
            if getattr(field, "write_only", False) or field.source == "*":
                continue
            path = field.source.replace(".", "__")
            if self._sortable(queryset.model, path):
                result[name] = path
        return result

    def get_valid_fields(
        self, queryset: QuerySet[Any], view: Any, context: Mapping[str, Any] | None = None
    ) -> list[tuple[str, str]]:
        return [(name, name) for name in self.sortable_fields(queryset, view)]

    def filter_queryset(self, request: Request, queryset: QuerySet[Any], view: Any) -> Any:
        if not _is_list(view) or self.ordering_param not in request.query_params:
            return queryset
        fields = self.sortable_fields(queryset, view)
        ordering: list[str] = []
        for term in request.query_params[self.ordering_param].split(","):
            term = term.strip()
            descending = term.startswith("-")
            path = fields.get(term.removeprefix("-"))
            if path:
                ordering.append(f"-{path}" if descending else path)
        if not ordering:
            return queryset
        return queryset.order_by(*ordering, "-pk" if ordering[0].startswith("-") else "pk")

    def get_schema_operation_parameters(self, view: Any) -> list[dict[str, Any]]:
        if not _is_list(view):
            return []
        params = super().get_schema_operation_parameters(view)
        queryset = getattr(view, "queryset", None)
        try:
            names = sorted(self.sortable_fields(queryset, view)) if queryset is not None else []
        except Exception:  # schema generation must not fail on an unusual serializer
            names = []
        for param in params:
            if names:
                param["schema"] = {"type": "string", "enum": names + [f"-{n}" for n in names]}
            param["description"] = (
                "Sort by one of these fields; prefix with '-' for descending order."
            )
        return params


class FieldFilter(filters.BaseFilterBackend):
    """Exact-match filters named in the view's `filter_fields` (`?status=open&unit=3`).

    `true`/`false` become booleans; a value of the wrong type yields an empty list instead of an
    error.
    """

    def filter_queryset(self, request: Request, queryset: QuerySet[Any], view: Any) -> Any:
        if not _is_list(view):
            return queryset
        params = request.query_params
        try:
            for name in getattr(view, "filter_fields", ()):
                if params.get(name, "") != "":
                    value: Any = params[name]
                    if value in ("true", "false"):
                        value = value == "true"
                    queryset = queryset.filter(**{name: value})
        except ValueError, DjangoValidationError:
            return queryset.none()
        return queryset

    def get_schema_operation_parameters(self, view: Any) -> list[dict[str, Any]]:
        if not _is_list(view):
            return []
        return [
            {
                "name": name,
                "required": False,
                "in": "query",
                "description": "Exact match",
                "schema": {"type": "string"},
            }
            for name in getattr(view, "filter_fields", ())
        ]
