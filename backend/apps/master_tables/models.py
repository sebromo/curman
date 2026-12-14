"""Master tables (cuadros maestros): institutional data tables whose structure is configured as
versioned definitions, filled per period and unit, validated, approved and exported.

The structure is data on purpose: the columns required by MEN/CNA formats and by each
institution change over time and must not need code changes. Values are stored per row as JSON
validated against the published column definitions (see docs/adr/0002-master-tables.md)."""

from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _


class DefinitionStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PUBLISHED = "published", _("Published")
    RETIRED = "retired", _("Retired")


class MasterTableDefinition(models.Model):
    code = models.SlugField(max_length=60)
    version = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=300)
    purpose = models.TextField(blank=True)
    source_reference = models.TextField(
        blank=True,
        help_text=_("Regulatory or institutional source of the format (pending validation)."),
    )
    data_sources = models.TextField(blank=True)
    requires_approval = models.BooleanField(
        default=True,
        help_text=_(
            "When on, a second person approves each table. When off, submitting a complete "
            "table finalizes it."
        ),
    )
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(
        max_length=10, choices=DefinitionStatus.choices, default=DefinitionStatus.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code", "-version"]
        permissions = [("publish_mastertabledefinition", "Can publish master table formats")]
        constraints = [
            models.UniqueConstraint(fields=["code", "version"], name="master_table_unique_version")
        ]

    def __str__(self) -> str:
        return f"{self.code} v{self.version}: {self.name}"


def ensure_definition_draft(definition_id: int) -> None:
    status = (
        MasterTableDefinition.objects.filter(pk=definition_id)
        .values_list("status", flat=True)
        .first()
    )
    if status is not None and status != DefinitionStatus.DRAFT:
        raise ValidationError(_("A published format cannot change; create a new version."))


class ColumnType(models.TextChoices):
    TEXT = "text", _("Text")
    INTEGER = "integer", _("Integer")
    DECIMAL = "decimal", _("Decimal")
    DATE = "date", _("Date")
    BOOLEAN = "boolean", _("Yes/No")
    CHOICE = "choice", _("Choice")


class MasterTableColumn(models.Model):
    definition = models.ForeignKey(
        MasterTableDefinition, on_delete=models.PROTECT, related_name="columns"
    )
    code = models.SlugField(max_length=60)
    label = models.CharField(max_length=200)
    help_text = models.TextField(blank=True)
    data_type = models.CharField(max_length=10, choices=ColumnType.choices)
    required = models.BooleanField(default=True)
    is_key = models.BooleanField(
        default=False, help_text=_("Key columns identify a row; their combination is unique.")
    )
    choices = models.JSONField(default=list, blank=True)
    min_value = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    max_value = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["definition", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["definition", "code"], name="master_column_unique")
        ]

    def __str__(self) -> str:
        return self.label

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_definition_draft(self.definition_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_definition_draft(self.definition_id)
        return super().delete(*args, **kwargs)


class SnapshotStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    SUBMITTED = "submitted", _("Submitted for review")
    APPROVED = "approved", _("Approved")


class MasterTableSnapshot(models.Model):
    """The table's content for one period and unit, frozen once approved."""

    definition = models.ForeignKey(
        MasterTableDefinition, on_delete=models.PROTECT, related_name="snapshots"
    )
    period = models.CharField(max_length=40)
    unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    process = models.ForeignKey(
        "quality_processes.QualityProcess",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    status = models.CharField(
        max_length=10, choices=SnapshotStatus.choices, default=SnapshotStatus.DRAFT
    )
    notes = models.TextField(blank=True)
    review_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["definition", "-period"]
        permissions = [("approve_mastertablesnapshot", "Can approve master tables")]
        constraints = [
            models.UniqueConstraint(
                fields=["definition", "period", "unit"], name="master_snapshot_unique_period_unit"
            )
        ]

    def __str__(self) -> str:
        return f"{self.definition.code} {self.period} {self.unit}"


def ensure_snapshot_draft(snapshot_id: int) -> None:
    status = (
        MasterTableSnapshot.objects.filter(pk=snapshot_id).values_list("status", flat=True).first()
    )
    if status is not None and status != SnapshotStatus.DRAFT:
        raise ValidationError(_("Only draft tables can change."))


class MasterTableRow(models.Model):
    snapshot = models.ForeignKey(MasterTableSnapshot, on_delete=models.PROTECT, related_name="rows")
    position = models.PositiveIntegerField(default=0)
    values = models.JSONField(default=dict)
    source_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["snapshot", "position", "id"]

    def save(self, *args: Any, **kwargs: Any) -> None:
        ensure_snapshot_draft(self.snapshot_id)
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        ensure_snapshot_draft(self.snapshot_id)
        return super().delete(*args, **kwargs)


class TableView(models.Model):
    """A saved way of processing a format's rows: filters, derived columns, grouping,
    aggregates and sorting, run in PostgreSQL (see `analysis.py`). Charts, indicators and
    reports read from views, so every number has one definition.

    The view reads the tables of one format version across periods and units; each reader only
    sees rows from tables in their own scope."""

    definition = models.ForeignKey(
        MasterTableDefinition, on_delete=models.PROTECT, related_name="views"
    )
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    spec = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    # The view of an earlier format version this one was copied from (see versions.py).
    source = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="copies"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["definition", "name", "id"]

    def __str__(self) -> str:
        return self.name


class ChartKind(models.TextChoices):
    BAR = "bar", _("Bars")
    GROUPED_BAR = "grouped_bar", _("Grouped bars")
    STACKED_BAR = "stacked_bar", _("Stacked bars")
    LINE = "line", _("Line")
    AREA = "area", _("Area")
    DONUT = "donut", _("Donut")
    PIE = "pie", _("Pie")
    SCATTER = "scatter", _("Scatter")


class TableChart(models.Model):
    """A chart of a view's output: which column goes on the category axis, which numeric
    columns are plotted and, optionally, which column splits the series. Drawn with Carbon
    Charts in the browser; the numbers always come from the view."""

    view = models.ForeignKey(TableView, on_delete=models.PROTECT, related_name="charts")
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=ChartKind.choices, default=ChartKind.BAR)
    category = models.CharField(
        max_length=60, help_text=_("Output column on the category axis (or pie slices).")
    )
    values = models.JSONField(
        default=list, help_text=_("Numeric output columns to plot; each is a series.")
    )
    series = models.CharField(
        max_length=60,
        blank=True,
        help_text=_("Optional output column whose values split the data into series."),
    )
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["view", "position", "id"]

    def __str__(self) -> str:
        return self.title


class TableIndicatorFeed(models.Model):
    """Feeds an indicator from a view: each result row becomes the indicator's observation for
    one period (and unit). Pushing records new observations, or revisions when the value
    changed, through the indicators module; the indicator keeps its own history."""

    view = models.ForeignKey(TableView, on_delete=models.PROTECT, related_name="feeds")
    indicator_code = models.SlugField(
        max_length=60, help_text=_("Code of the indicator; its current published version is fed.")
    )
    period_column = models.CharField(max_length=60, default="period")
    unit_column = models.CharField(
        max_length=60,
        blank=True,
        help_text=_(
            "Optional output column with unit codes; without it, every row is for the "
            "indicator's own unit."
        ),
    )
    value_column = models.CharField(max_length=60, blank=True)
    numerator_column = models.CharField(max_length=60, blank=True)
    denominator_column = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)
    last_pushed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["view", "indicator_code", "id"]

    def __str__(self) -> str:
        return f"{self.view} → {self.indicator_code}"


class DatasetReport(models.Model):
    """A report (or on-screen dashboard): an ordered list of text, tables and charts, each table
    or chart read from a dataset view when the report is opened, for the person reading it."""

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    responsible_unit = models.ForeignKey(
        "organization.OrganizationalUnit", on_delete=models.PROTECT, related_name="+"
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title", "id"]

    def __str__(self) -> str:
        return self.title


class BlockKind(models.TextChoices):
    TEXT = "text", _("Text")
    TABLE = "table", _("Table of a view")
    CHART = "chart", _("Chart")


class ReportBlock(models.Model):
    """One part of a report: a paragraph, a view's result as a table, or a saved chart."""

    report = models.ForeignKey(DatasetReport, on_delete=models.PROTECT, related_name="blocks")
    position = models.PositiveIntegerField(default=0)
    kind = models.CharField(max_length=8, choices=BlockKind.choices)
    heading = models.CharField(max_length=200, blank=True)
    text = models.TextField(blank=True)
    view = models.ForeignKey(
        TableView, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    chart = models.ForeignKey(
        TableChart, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["report", "position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(kind="text", view__isnull=True, chart__isnull=True)
                    & ~models.Q(text="")
                )
                | models.Q(kind="table", view__isnull=False, chart__isnull=True)
                | models.Q(kind="chart", chart__isnull=False, view__isnull=True),
                name="report_block_matches_kind",
            )
        ]

    def __str__(self) -> str:
        return f"{self.report} #{self.position} {self.kind}"


class IssuedReport(models.Model):
    """A report as it was issued: the text, tables and charts it showed, with copies of the
    view and chart definitions behind them. A live report changes when views are edited or
    tables approved; an issued copy never does, so it can stand as an accreditation record."""

    report = models.ForeignKey(DatasetReport, on_delete=models.PROTECT, related_name="issues")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    note = models.CharField(max_length=300, blank=True)
    # The rendered report (see reports.render) and the definitions it used (reports.sources).
    content = models.JSONField()
    sources = models.JSONField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        permissions = [("issue_datasetreport", "Can issue reports")]

    def __str__(self) -> str:
        return f"{self.title} ({self.issued_at:%Y-%m-%d})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk is not None:
            raise ValidationError(_("An issued report cannot be changed."))
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValidationError(_("An issued report cannot be deleted."))
