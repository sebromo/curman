"""Reports and dashboards built from dataset views.

A report is an ordered list of blocks: text, a view's result as a table, or a saved chart. The
numbers are never stored in the report: each table or chart block runs its view when the report
is opened, for the person reading it, so every reader sees only rows in their own scope and the
report always matches the data.
"""

from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext as _

from apps.access_control.services import scope_q
from apps.audit import services as audit
from apps.identity.models import User
from common import exports

from . import analysis
from .models import BlockKind, DatasetReport, ReportBlock, TableChart, TableView

PERM_VIEW_VIEWS = "master_tables.view_tableview"


def readable_views(actor: User) -> QuerySet[TableView]:
    views = TableView.objects.filter(is_active=True)
    scope = scope_q(actor, PERM_VIEW_VIEWS, "definition__responsible_unit__path")
    return views if scope is None else views.filter(scope)


def check_block(actor: User, kind: str, view: TableView | None, chart: TableChart | None) -> None:
    """A block may only show views the author can read."""
    target = view if kind == BlockKind.TABLE else chart.view if chart else None
    if target is not None and not readable_views(actor).filter(pk=target.pk).exists():
        field = "view" if kind == BlockKind.TABLE else "chart"
        raise ValidationError({field: _("Choose a view you can read.")})


def _blocks(report: DatasetReport) -> QuerySet[ReportBlock]:
    return report.blocks.select_related("view__definition", "chart__view__definition")


def render(report: DatasetReport, actor: User) -> dict[str, Any]:
    """The report with each block's data, run now for `actor`. A block whose view fails (for
    example after its format changed) carries an error instead of breaking the report."""
    blocks: list[dict[str, Any]] = []
    # Blocks that show the same view (a table and its chart) run it once.
    runs: dict[int, tuple[dict[str, Any] | None, str]] = {}
    for block in _blocks(report):
        item: dict[str, Any] = {
            "id": block.pk,
            "position": block.position,
            "kind": block.kind,
            "heading": block.heading,
            "text": block.text,
            "view": block.view_id,
            "chart": None,
            "result": None,
            "error": "",
        }
        view = block.view if block.kind == BlockKind.TABLE else None
        if block.kind == BlockKind.CHART and block.chart is not None:
            chart = block.chart
            view = chart.view
            item["chart"] = {
                "id": chart.pk,
                "view": chart.view_id,
                "title": chart.title,
                "kind": chart.kind,
                "category": chart.category,
                "values": chart.values,
                "series": chart.series,
            }
        if view is not None:
            if view.pk not in runs:
                try:
                    runs[view.pk] = (analysis.run(view, actor), "")
                except ValidationError as error:
                    runs[view.pk] = (None, " ".join(error.messages))
            item["result"], item["error"] = runs[view.pk]
        blocks.append(item)
    return {
        "id": report.pk,
        "title": report.title,
        "description": report.description,
        "blocks": blocks,
    }


def export_tables(report: DatasetReport, actor: User) -> list[exports.Table]:
    """One sheet per table or chart block, with the data the reader sees."""
    tables: list[exports.Table] = []
    for block in render(report, actor)["blocks"]:
        result = block["result"]
        if not result:
            continue
        title = block["heading"] or (block["chart"] or {}).get("title") or report.title
        columns = result["columns"]
        tables.append(
            exports.Table(
                title=title,
                headers=[c["label"] for c in columns],
                rows=[[row.get(c["code"]) for c in columns] for row in result["rows"]],
            )
        )
    return tables


@transaction.atomic
def reorder(report: DatasetReport, block_ids: list[int], actor: User) -> None:
    """Puts every block of the report in the given order at once, so a failure never leaves
    half of a move applied."""
    blocks = {b.pk: b for b in ReportBlock.objects.select_for_update().filter(report=report)}
    if len(block_ids) != len(set(block_ids)) or set(block_ids) != set(blocks):
        raise ValidationError({"blocks": _("List every block of the report once.")})
    changed = []
    for position, pk in enumerate(block_ids, start=1):
        block = blocks[pk]
        if block.position != position:
            block.position = position
            changed.append(block)
    ReportBlock.objects.bulk_update(changed, ["position"])
    audit.record(actor=actor, action="master_tables.report_reorder", entity=report)
