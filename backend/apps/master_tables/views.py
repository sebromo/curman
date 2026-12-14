"""Master table formats, their columns, filled tables per period and exports."""

from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count
from django.http import HttpResponse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import mixins, serializers
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access_control.drf import ScopedReadOnlyViewSet, ScopedViewSet, convert_errors
from apps.audit import services as audit
from common import exports

from . import analysis, feeds, imports, reports, services, versions
from .models import (
    BlockKind,
    ChartKind,
    DatasetReport,
    DefinitionStatus,
    IssuedReport,
    MasterTableColumn,
    MasterTableDefinition,
    MasterTableSnapshot,
    ReportBlock,
    SnapshotStatus,
    TableChart,
    TableIndicatorFeed,
    TableView,
)

MODULE = "master_tables"


def _domain(fn: Any) -> Any:
    try:
        return fn()
    except DjangoValidationError as exc:
        raise convert_errors(exc) from exc


class ColumnSerializer(serializers.ModelSerializer[MasterTableColumn]):
    class Meta:
        model = MasterTableColumn
        fields = [
            "id",
            "definition",
            "code",
            "label",
            "help_text",
            "data_type",
            "required",
            "is_key",
            "choices",
            "min_value",
            "max_value",
            "position",
        ]

    def validate_choices(self, value: Any) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise serializers.ValidationError(_("Expected a list of texts."))
        return value


class DefinitionSerializer(serializers.ModelSerializer[MasterTableDefinition]):
    columns = ColumnSerializer(many=True, read_only=True)
    responsible_unit_label = serializers.CharField(
        source="responsible_unit.__str__", read_only=True
    )

    class Meta:
        model = MasterTableDefinition
        fields = [
            "id",
            "code",
            "version",
            "name",
            "purpose",
            "source_reference",
            "data_sources",
            "requires_approval",
            "responsible_unit",
            "responsible_unit_label",
            "status",
            "published_at",
            "created_at",
            "columns",
        ]
        read_only_fields = ["version", "status", "published_at", "created_at"]


class SnapshotSerializer(serializers.ModelSerializer[MasterTableSnapshot]):
    definition_label = serializers.CharField(source="definition.__str__", read_only=True)
    requires_approval = serializers.BooleanField(
        source="definition.requires_approval", read_only=True
    )
    unit_label = serializers.CharField(source="unit.__str__", read_only=True)
    approved_by_username = serializers.CharField(
        source="approved_by.username", read_only=True, default=None, allow_null=True
    )
    row_count = serializers.SerializerMethodField()
    # Approved by a second person, as opposed to finalized by whoever submitted it.
    reviewed = serializers.SerializerMethodField()

    class Meta:
        model = MasterTableSnapshot
        fields = [
            "id",
            "definition",
            "definition_label",
            "requires_approval",
            "period",
            "unit",
            "unit_label",
            "process",
            "status",
            "notes",
            "review_notes",
            "created_at",
            "approved_by_username",
            "approved_at",
            "reviewed",
            "row_count",
        ]
        read_only_fields = ["status", "review_notes", "created_at", "approved_at"]

    def get_row_count(self, obj: MasterTableSnapshot) -> int:
        annotated: int | None = getattr(obj, "row_total", None)  # set by the list queryset
        return annotated if annotated is not None else obj.rows.count()

    def get_reviewed(self, obj: MasterTableSnapshot) -> bool:
        return (
            obj.status == SnapshotStatus.APPROVED
            and obj.approved_by_id is not None
            and obj.approved_by_id != obj.submitted_by_id
        )


class RowsSerializer(serializers.Serializer[None]):
    rows = serializers.ListField(child=serializers.DictField())


class ProblemSerializer(serializers.Serializer[None]):
    row = serializers.IntegerField()
    messages = serializers.DictField(child=serializers.CharField())


class QualitySerializer(serializers.Serializer[None]):
    rows = serializers.IntegerField()
    completeness = serializers.FloatField(allow_null=True)
    problems = ProblemSerializer(many=True)


class RowsOutSerializer(serializers.Serializer[None]):
    rows = serializers.ListField(child=serializers.DictField())
    quality = QualitySerializer()


class TableImportUploadSerializer(serializers.Serializer[None]):
    file = serializers.FileField(help_text="CSV, TXT, JSON or XLSX.")
    mapping = serializers.JSONField(
        required=False,
        help_text="Column code → file header (or null). Omit to use the suggested mapping.",
    )
    mode = serializers.ChoiceField(choices=["replace", "append"], default="replace")

    def validate_mapping(self, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or not all(
            isinstance(v, str | type(None)) for v in value.values()
        ):
            raise serializers.ValidationError(_("Use an object of column codes to file headers."))
        return value


class TableImportPreviewSerializer(serializers.Serializer[None]):
    format = serializers.ChoiceField(choices=list(imports.FORMATS))
    headers = serializers.ListField(child=serializers.CharField())
    mapping = serializers.DictField(child=serializers.CharField(allow_null=True))
    unmapped_headers = serializers.ListField(child=serializers.CharField())
    total_rows = serializers.IntegerField()
    sample = serializers.ListField(child=serializers.DictField())
    problem_count = serializers.IntegerField()
    problems = ProblemSerializer(many=True)


class MasterTableReviewSerializer(serializers.Serializer[None]):
    approve = serializers.BooleanField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class DefinitionViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = MasterTableDefinition.objects.select_related("responsible_unit").prefetch_related(
        "columns"
    )
    serializer_class = DefinitionSerializer
    unit_field = "responsible_unit"
    filter_fields = ("code", "status", "responsible_unit")
    search_fields = ("code", "name")
    http_method_names = ["get", "post", "patch", "head", "options"]
    action_permissions = {
        "publish": services.PERM_PUBLISH,
        "new_version": services.PERM_CHANGE_DEF,
    }

    def perform_create(self, serializer: Any) -> None:
        self.check_scope_for_data(serializer.validated_data)
        instance = serializer.save(created_by=self.actor)
        audit.record(actor=self.actor, action="create", entity=instance)

    def perform_update(self, serializer: Any) -> None:
        if serializer.instance.status != DefinitionStatus.DRAFT:
            raise convert_errors(
                DjangoValidationError(_("A published format cannot change; create a new version."))
            )
        super().perform_update(serializer)

    @extend_schema(request=None, responses=DefinitionSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request: Request, pk: str | None = None) -> Response:
        obj = _domain(
            lambda: services.publish_definition(
                definition_id=self.get_object().pk, actor=self.actor
            )
        )
        return Response(DefinitionSerializer(obj).data)

    @extend_schema(request=None, responses={201: DefinitionSerializer})
    @action(detail=True, methods=["post"], url_path="new-version")
    def new_version(self, request: Request, pk: str | None = None) -> Response:
        obj = _domain(
            lambda: services.new_version(definition_id=self.get_object().pk, actor=self.actor)
        )
        return Response(DefinitionSerializer(obj).data, status=201)


class ColumnViewSet(mixins.DestroyModelMixin, ScopedViewSet):
    module_code = MODULE
    queryset = MasterTableColumn.objects.select_related("definition__responsible_unit")
    serializer_class = ColumnSerializer
    unit_field = "definition__responsible_unit"
    filter_fields = ("definition",)
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def required_permission(self) -> str | None:
        if self.action in ("list", "retrieve"):
            return "master_tables.view_mastertabledefinition"
        return services.PERM_CHANGE_DEF

    def perform_destroy(self, instance: MasterTableColumn) -> None:
        _domain(instance.delete)
        audit.record(actor=self.actor, action="delete", entity=instance.definition)


def _table(snapshot: MasterTableSnapshot) -> exports.Table:
    columns = list(snapshot.definition.columns.all())
    return exports.Table(
        title=snapshot.definition.code,
        headers=[c.label for c in columns],
        rows=[[r.values.get(c.code) for c in columns] for r in snapshot.rows.all()],
    )


class SnapshotViewSet(ScopedViewSet):
    module_code = MODULE
    queryset = MasterTableSnapshot.objects.select_related(
        "definition", "unit", "approved_by"
    ).annotate(row_total=Count("rows"))
    serializer_class = SnapshotSerializer
    unit_field = "unit"
    filter_fields = ("definition", "period", "unit", "status", "process")
    search_fields = ("period", "definition__code", "definition__name")
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    action_permissions = {
        "rows": "master_tables.view_mastertablesnapshot",
        "set_rows": services.PERM_FILL,
        "submit": services.PERM_FILL,
        "review": services.PERM_APPROVE,
        "export": "master_tables.view_mastertablesnapshot",
        "import_preview": services.PERM_FILL,
        "import_file": services.PERM_FILL,
    }

    def perform_create(self, serializer: Any) -> None:
        serializer.instance = _domain(
            lambda: services.create_snapshot(data=dict(serializer.validated_data), actor=self.actor)
        )

    def perform_update(self, serializer: Any) -> None:
        services_fields = {"notes"}
        if set(serializer.validated_data) - services_fields:
            raise convert_errors(DjangoValidationError(_("Only the notes can be edited.")))
        if serializer.instance.status != "draft":
            raise convert_errors(DjangoValidationError(_("Only draft tables can change.")))
        super().perform_update(serializer)

    @extend_schema(responses=RowsOutSerializer)
    @action(detail=True, methods=["get"])
    def rows(self, request: Request, pk: str | None = None) -> Response:
        snapshot = self.get_object()
        return Response(
            {
                "rows": [r.values for r in snapshot.rows.all()],
                "quality": services.quality(snapshot),
            }
        )

    @extend_schema(request=RowsSerializer, responses=QualitySerializer)
    @rows.mapping.put
    def set_rows(self, request: Request, pk: str | None = None) -> Response:
        body = RowsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        snapshot = self.get_object()
        _domain(
            lambda: services.replace_rows(
                snapshot_id=snapshot.pk, rows=body.validated_data["rows"], actor=self.actor
            )
        )
        return Response(services.quality(MasterTableSnapshot.objects.get(pk=snapshot.pk)))

    def _upload(self) -> dict[str, Any]:
        body = TableImportUploadSerializer(data=self.request.data)
        body.is_valid(raise_exception=True)
        upload = body.validated_data["file"]
        return {
            "snapshot_id": self.get_object().pk,
            "filename": upload.name or "",
            "content": upload.read(imports.MAX_IMPORT_BYTES + 1),
            "mapping": body.validated_data.get("mapping"),
            "actor": self.actor,
            "mode": body.validated_data["mode"],
        }

    @extend_schema(
        request={"multipart/form-data": TableImportUploadSerializer},
        responses=TableImportPreviewSerializer,
    )
    @action(
        detail=True, methods=["post"], url_path="import/preview", parser_classes=[MultiPartParser]
    )
    def import_preview(self, request: Request, pk: str | None = None) -> Response:
        args = self._upload()
        del args["mode"]
        return Response(_domain(lambda: services.preview_import(**args)))

    @extend_schema(
        request={"multipart/form-data": TableImportUploadSerializer}, responses=QualitySerializer
    )
    @action(detail=True, methods=["post"], url_path="import", parser_classes=[MultiPartParser])
    def import_file(self, request: Request, pk: str | None = None) -> Response:
        args = self._upload()
        return Response(_domain(lambda: services.apply_import(**args)))

    @extend_schema(request=None, responses=SnapshotSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: str | None = None) -> Response:
        obj = _domain(lambda: services.submit(snapshot_id=self.get_object().pk, actor=self.actor))
        return Response(SnapshotSerializer(obj).data)

    @extend_schema(request=MasterTableReviewSerializer, responses=SnapshotSerializer)
    @action(detail=True, methods=["post"])
    def review(self, request: Request, pk: str | None = None) -> Response:
        body = MasterTableReviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        obj = _domain(
            lambda: services.review(
                snapshot_id=self.get_object().pk,
                approve=body.validated_data["approve"],
                notes=body.validated_data["notes"],
                actor=self.actor,
            )
        )
        return Response(SnapshotSerializer(obj).data)

    @extend_schema(
        parameters=[OpenApiParameter("as", str, enum=["csv", "xlsx"], required=False)],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"])
    def export(self, request: Request, pk: str | None = None) -> HttpResponse:
        snapshot = self.get_object()
        table = _table(snapshot)
        name = f"{snapshot.definition.code}-{snapshot.period}".replace(" ", "_")
        audit.record(actor=self.actor, action="master_tables.export", entity=snapshot)
        if request.query_params.get("as") == "xlsx":
            return exports.file_response(exports.xlsx_bytes([table]), exports.XLSX, f"{name}.xlsx")
        return exports.file_response(exports.csv_bytes(table), exports.CSV, f"{name}.csv")


class ViewArgSerializer(serializers.Serializer[None]):
    column = serializers.CharField(required=False)
    value = serializers.JSONField(required=False)


class ViewDerivedSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    op = serializers.ChoiceField(choices=sorted(analysis.DERIVED_OPS))
    args = ViewArgSerializer(many=True)

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        return {**super().get_fields(), "label": serializers.CharField(required=False)}


class ViewFilterSerializer(serializers.Serializer[None]):
    column = serializers.CharField()
    op = serializers.ChoiceField(choices=sorted(analysis.FILTER_OPS))
    value = serializers.JSONField(required=False)


class ViewAggregateSerializer(serializers.Serializer[None]):
    code = serializers.CharField()
    fn = serializers.ChoiceField(choices=sorted(analysis.AGGREGATES))
    column = serializers.CharField(required=False)

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        return {**super().get_fields(), "label": serializers.CharField(required=False)}


class ViewSortSerializer(serializers.Serializer[None]):
    column = serializers.CharField()
    desc = serializers.BooleanField(required=False)


class ViewSpecSerializer(serializers.Serializer[None]):
    """Documents a view's spec for the schema; `analysis.py` validates it."""

    statuses = serializers.ListField(
        child=serializers.ChoiceField(choices=["draft", "submitted", "approved"]), required=False
    )
    derived = ViewDerivedSerializer(many=True, required=False)
    filters = ViewFilterSerializer(many=True, required=False)
    group_by = serializers.ListField(child=serializers.CharField(), required=False)
    aggregates = ViewAggregateSerializer(many=True, required=False)
    select = serializers.ListField(child=serializers.CharField(), required=False)
    sort = ViewSortSerializer(many=True, required=False)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=analysis.MAX_LIMIT)


@extend_schema_field(ViewSpecSerializer)
class SpecField(serializers.JSONField):
    pass


class TableViewSerializer(serializers.ModelSerializer[TableView]):
    definition_label = serializers.CharField(source="definition.__str__", read_only=True)
    # "retired" once a newer version of the format is published: the view can be copied to it.
    definition_status = serializers.CharField(source="definition.status", read_only=True)
    spec = SpecField(
        required=False,
        help_text="Filters, derived columns, grouping, aggregates, select, sort and limit "
        "(see master_tables/analysis.py).",
    )

    class Meta:
        model = TableView
        fields = [
            "id",
            "definition",
            "definition_label",
            "definition_status",
            "name",
            "description",
            "spec",
            "is_active",
            "source",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["source", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        definition = attrs.get("definition", getattr(instance, "definition", None))
        if instance is not None and definition != instance.definition:
            raise serializers.ValidationError(
                {"definition": _("A view cannot move to another format; create a new view.")}
            )
        spec = attrs.get("spec", getattr(instance, "spec", {}))
        # Running the view checks every part of the spec against the format's columns.
        _domain(
            lambda: analysis.run(
                TableView(definition=definition, spec=spec), self.context["request"].user
            )
        )
        return attrs


class ViewColumnSerializer(serializers.Serializer[None]):
    # Declared in get_fields: "label" would shadow the serializer's own attribute.
    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        return {
            "code": serializers.CharField(),
            "label": serializers.CharField(),
            "type": serializers.ChoiceField(choices=["text", "number", "date", "boolean"]),
        }


class ViewResultSerializer(serializers.Serializer[None]):
    columns = ViewColumnSerializer(many=True)
    rows = serializers.ListField(child=serializers.DictField())
    truncated = serializers.BooleanField()


class ViewPreviewSerializer(serializers.Serializer[None]):
    definition = serializers.PrimaryKeyRelatedField(queryset=MasterTableDefinition.objects.all())
    spec = SpecField()


class ViewCopySerializer(serializers.Serializer[None]):
    # Leave out to copy to the format's current published version.
    definition = serializers.PrimaryKeyRelatedField(
        queryset=MasterTableDefinition.objects.all(), required=False
    )


class TableViewViewSet(ScopedViewSet):
    """Saved dataset views and their results. Results only include rows of tables the reader
    may see, whoever saved the view."""

    module_code = MODULE
    queryset = TableView.objects.select_related("definition")
    serializer_class = TableViewSerializer
    unit_field = "definition__responsible_unit"
    filter_fields = ("definition", "is_active")
    search_fields = ("name", "description", "definition__code", "definition__name")
    action_permissions = {
        "results": "master_tables.view_tableview",
        "preview": "master_tables.view_tableview",
        "copy_to_version": "master_tables.add_tableview",
    }

    def perform_create(self, serializer: Any) -> None:
        serializer.validated_data["created_by"] = self.actor
        super().perform_create(serializer)

    @extend_schema(responses=ViewResultSerializer)
    @action(detail=True, methods=["get"])
    def results(self, request: Request, pk: str | None = None) -> Response:
        return Response(_domain(lambda: analysis.run(self.get_object(), self.actor)))

    @extend_schema(request=ViewCopySerializer, responses={201: TableViewSerializer})
    @action(detail=True, methods=["post"], url_path="copy-to-version")
    def copy_to_version(self, request: Request, pk: str | None = None) -> Response:
        """Copy the view, with its charts and feeds, to another version of its format."""
        body = ViewCopySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        view = self.get_object()
        target = body.validated_data.get("definition") or versions.current_version(view)
        copy = versions.copy_view(view_id=view.pk, definition_id=target.pk, actor=self.actor)
        return Response(TableViewSerializer(copy).data, status=201)

    @extend_schema(request=ViewPreviewSerializer, responses=ViewResultSerializer)
    @action(detail=False, methods=["post"])
    def preview(self, request: Request) -> Response:
        """Run an unsaved spec, to try a view while building it."""
        body = ViewPreviewSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        definition = body.validated_data["definition"]
        self.check_scope_for_data({"definition": definition})
        view = TableView(definition=definition, spec=body.validated_data["spec"])
        return Response(_domain(lambda: analysis.run(view, self.actor)))


class TableChartSerializer(serializers.ModelSerializer[TableChart]):
    view_name = serializers.CharField(source="view.name", read_only=True)
    values = serializers.ListField(child=serializers.CharField(), min_length=1, max_length=10)

    class Meta:
        model = TableChart
        fields = [
            "id",
            "view",
            "view_name",
            "title",
            "kind",
            "category",
            "values",
            "series",
            "position",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance

        def current(name: str, default: Any = None) -> Any:
            return attrs.get(name, getattr(instance, name, default))

        view = current("view")
        if instance is not None and view != instance.view:
            raise serializers.ValidationError(
                {"view": _("A chart cannot move to another view; create a new chart.")}
            )
        _domain(
            lambda: analysis.check_chart(
                view,
                self.context["request"].user,
                kind=current("kind", "bar"),
                category=current("category", ""),
                values=current("values", []),
                series=current("series", ""),
            )
        )
        return attrs


class TableChartViewSet(ScopedViewSet):
    """Charts of dataset views. Their data is the view's result for the reader."""

    module_code = MODULE
    queryset = TableChart.objects.select_related("view__definition")
    serializer_class = TableChartSerializer
    unit_field = "view__definition__responsible_unit"
    filter_fields = ("view", "kind", "is_active")
    search_fields = ("title", "view__name")
    action_permissions = {"data": "master_tables.view_tablechart"}

    def perform_create(self, serializer: Any) -> None:
        serializer.validated_data["created_by"] = self.actor
        super().perform_create(serializer)

    @extend_schema(responses=ViewResultSerializer)
    @action(detail=True, methods=["get"])
    def data(self, request: Request, pk: str | None = None) -> Response:
        chart = self.get_object()
        return Response(_domain(lambda: analysis.run(chart.view, self.actor)))


class TableIndicatorFeedSerializer(serializers.ModelSerializer[TableIndicatorFeed]):
    view_name = serializers.CharField(source="view.name", read_only=True)

    class Meta:
        model = TableIndicatorFeed
        fields = [
            "id",
            "view",
            "view_name",
            "indicator_code",
            "period_column",
            "unit_column",
            "value_column",
            "numerator_column",
            "denominator_column",
            "is_active",
            "last_pushed_at",
            "created_at",
        ]
        read_only_fields = ["last_pushed_at", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        fields = {
            name: attrs.get(name, getattr(instance, name, ""))
            for name in (
                "view",
                "indicator_code",
                "period_column",
                "unit_column",
                "value_column",
                "numerator_column",
                "denominator_column",
            )
        }
        if instance is not None and fields["view"] != instance.view:
            raise serializers.ValidationError(
                {"view": _("A feed cannot move to another view; create a new feed.")}
            )
        if not fields["period_column"]:
            fields["period_column"] = "period"
        _domain(lambda: feeds.check_feed(fields["view"], self.context["request"].user, fields))
        return attrs


class FeedPushResultSerializer(serializers.Serializer[None]):
    created = serializers.IntegerField()
    revised = serializers.IntegerField()
    unchanged = serializers.IntegerField()


class TableIndicatorFeedViewSet(ScopedViewSet):
    """Feeds of indicators from dataset views. Pushing also needs permission to record the
    indicator's observations, which the indicators module checks for every row."""

    module_code = MODULE
    queryset = TableIndicatorFeed.objects.select_related("view__definition")
    serializer_class = TableIndicatorFeedSerializer
    unit_field = "view__definition__responsible_unit"
    filter_fields = ("view", "indicator_code", "is_active")
    search_fields = ("indicator_code", "view__name")
    action_permissions = {"push": "master_tables.change_tableindicatorfeed"}

    def perform_create(self, serializer: Any) -> None:
        serializer.validated_data["created_by"] = self.actor
        super().perform_create(serializer)

    @extend_schema(request=None, responses=FeedPushResultSerializer)
    @action(detail=True, methods=["post"])
    def push(self, request: Request, pk: str | None = None) -> Response:
        feed = self.get_object()
        return Response(_domain(lambda: feeds.push(feed_id=feed.pk, actor=self.actor)))


class DatasetReportSerializer(serializers.ModelSerializer[DatasetReport]):
    responsible_unit_label = serializers.CharField(source="responsible_unit.name", read_only=True)

    class Meta:
        model = DatasetReport
        fields = [
            "id",
            "title",
            "description",
            "responsible_unit",
            "responsible_unit_label",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class ReportChartSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    view = serializers.IntegerField()
    title = serializers.CharField()
    kind = serializers.ChoiceField(choices=ChartKind.choices)
    category = serializers.CharField()
    values = serializers.ListField(child=serializers.CharField())
    series = serializers.CharField(allow_blank=True)


class RenderedBlockSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    position = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=BlockKind.choices)
    heading = serializers.CharField(allow_blank=True)
    text = serializers.CharField(allow_blank=True)
    view = serializers.IntegerField(allow_null=True)
    chart = ReportChartSerializer(allow_null=True)
    result = ViewResultSerializer(allow_null=True)
    error = serializers.CharField(allow_blank=True)


class RenderedReportSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    title = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    blocks = RenderedBlockSerializer(many=True)


class IssueRequestSerializer(serializers.Serializer[None]):
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class IssuedSourceChartSerializer(serializers.Serializer[None]):
    id = serializers.IntegerField()
    title = serializers.CharField()
    kind = serializers.ChoiceField(choices=ChartKind.choices)
    category = serializers.CharField()
    values = serializers.ListField(child=serializers.CharField())
    series = serializers.CharField(allow_blank=True)


class IssuedSourceSerializer(serializers.Serializer[None]):
    view = serializers.IntegerField()
    name = serializers.CharField()
    format = serializers.CharField()
    format_name = serializers.CharField()
    version = serializers.IntegerField()
    spec = SpecField()
    charts = IssuedSourceChartSerializer(many=True)


class IssuedReportSerializer(serializers.ModelSerializer[IssuedReport]):
    """An issued report. Read-only: issued copies are never changed or deleted."""

    content = RenderedReportSerializer(read_only=True)
    sources = IssuedSourceSerializer(many=True, read_only=True)
    issued_by_username = serializers.CharField(source="issued_by.username", read_only=True)

    class Meta:
        model = IssuedReport
        fields = [
            "id",
            "report",
            "title",
            "description",
            "note",
            "issued_by_username",
            "issued_at",
            "content",
            "sources",
        ]
        read_only_fields = fields


class IssuedReportListSerializer(serializers.ModelSerializer[IssuedReport]):
    issued_by_username = serializers.CharField(source="issued_by.username", read_only=True)

    class Meta:
        model = IssuedReport
        fields = ["id", "report", "title", "note", "issued_by_username", "issued_at"]
        read_only_fields = fields


class ReportOrderSerializer(serializers.Serializer[None]):
    blocks = serializers.ListField(child=serializers.IntegerField(), max_length=500)


class DatasetReportViewSet(ScopedViewSet):
    """Reports and dashboards: ordered text, tables and charts read from dataset views, run for
    the reader when opened."""

    module_code = MODULE
    queryset = DatasetReport.objects.select_related("responsible_unit")
    serializer_class = DatasetReportSerializer
    unit_field = "responsible_unit"
    filter_fields = ("responsible_unit", "is_active")
    search_fields = ("title", "description")
    action_permissions = {
        "render": "master_tables.view_datasetreport",
        "export": "master_tables.view_datasetreport",
        "reorder": "master_tables.change_datasetreport",
        "issue": "master_tables.issue_datasetreport",
    }

    def perform_create(self, serializer: Any) -> None:
        serializer.validated_data["created_by"] = self.actor
        super().perform_create(serializer)

    @extend_schema(responses=RenderedReportSerializer)
    @action(detail=True, methods=["get"], pagination_class=None)
    def render(self, request: Request, pk: str | None = None) -> Response:
        return Response(reports.render(self.get_object(), self.actor))

    @extend_schema(request=IssueRequestSerializer, responses={201: IssuedReportSerializer})
    @action(detail=True, methods=["post"])
    def issue(self, request: Request, pk: str | None = None) -> Response:
        """Freeze the report as it shows now, as a read-only issued copy."""
        body = IssueRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        issued = reports.issue(self.get_object(), self.actor, body.validated_data["note"])
        return Response(IssuedReportSerializer(issued).data, status=201)

    @extend_schema(request=ReportOrderSerializer, responses=RenderedReportSerializer)
    @action(detail=True, methods=["post"], pagination_class=None)
    def reorder(self, request: Request, pk: str | None = None) -> Response:
        """Saves the order of all the report's blocks in one transaction."""
        body = ReportOrderSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        report = self.get_object()
        reports.reorder(report, body.validated_data["blocks"], self.actor)
        return Response(reports.render(report, self.actor))

    @extend_schema(
        parameters=[OpenApiParameter("as", str, enum=["xlsx"], required=False)],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"])
    def export(self, request: Request, pk: str | None = None) -> HttpResponse:
        report = self.get_object()
        tables = reports.export_tables(report, self.actor)
        if not tables:
            raise serializers.ValidationError(_("The report has no tables or charts to export."))
        audit.record(actor=self.actor, action="master_tables.report_export", entity=report)
        name = f"report-{report.pk}"
        return exports.file_response(exports.xlsx_bytes(tables), exports.XLSX, f"{name}.xlsx")


class ReportBlockSerializer(serializers.ModelSerializer[ReportBlock]):
    class Meta:
        model = ReportBlock
        fields = ["id", "report", "position", "kind", "heading", "text", "view", "chart"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance

        def current(name: str) -> Any:
            return attrs.get(name, getattr(instance, name, None))

        if instance is not None and current("report") != instance.report:
            raise serializers.ValidationError(
                {"report": _("A block cannot move to another report.")}
            )
        kind, view, chart = current("kind"), current("view"), current("chart")
        text = (current("text") or "").strip()
        if kind == BlockKind.TEXT and (not text or view or chart):
            raise serializers.ValidationError({"text": _("A text block needs text only.")})
        if kind == BlockKind.TABLE and (view is None or chart):
            raise serializers.ValidationError({"view": _("Choose the view to show as a table.")})
        if kind == BlockKind.CHART and (chart is None or view):
            raise serializers.ValidationError({"chart": _("Choose the chart to show.")})
        _domain(lambda: reports.check_block(self.context["request"].user, kind, view, chart))
        return attrs


class ReportBlockViewSet(mixins.DestroyModelMixin, ScopedViewSet):
    """Blocks of a report. They are presentation, not records, so they can be removed."""

    module_code = MODULE
    queryset = ReportBlock.objects.select_related("report")
    serializer_class = ReportBlockSerializer
    unit_field = "report__responsible_unit"
    filter_fields = ("report", "kind")
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def required_permission(self) -> str | None:
        # Blocks are part of their report: reading or editing them uses the report's permissions.
        if self.action in ("list", "retrieve"):
            return "master_tables.view_datasetreport"
        return "master_tables.change_datasetreport"

    def perform_destroy(self, instance: ReportBlock) -> None:
        instance.delete()
        audit.record(actor=self.actor, action="update", entity=instance.report)


class IssuedReportViewSet(ScopedReadOnlyViewSet):
    """Issued copies of reports, read with the report's permission and scope. The list leaves
    out their content; open one to read it."""

    module_code = MODULE
    queryset = IssuedReport.objects.select_related("issued_by")
    serializer_class = IssuedReportSerializer
    unit_field = "report__responsible_unit"
    filter_fields = ("report",)
    search_fields = ("title", "note")
    action_permissions = {
        "list": "master_tables.view_datasetreport",
        "retrieve": "master_tables.view_datasetreport",
        "export": "master_tables.view_datasetreport",
    }

    def get_serializer_class(self) -> Any:
        return IssuedReportListSerializer if self.action == "list" else IssuedReportSerializer

    @extend_schema(
        parameters=[OpenApiParameter("as", str, enum=["xlsx"], required=False)],
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
    )
    @action(detail=True, methods=["get"])
    def export(self, request: Request, pk: str | None = None) -> HttpResponse:
        issued = self.get_object()
        tables = reports.tables_of(issued.content)
        if not tables:
            raise serializers.ValidationError(_("The report has no tables or charts to export."))
        name = f"report-{issued.report_id}-issued-{issued.issued_at:%Y%m%d}"
        return exports.file_response(exports.xlsx_bytes(tables), exports.XLSX, f"{name}.xlsx")
