"""Carrying dataset views over to a new version of their format.

A view reads the tables of one format version. When a new version is published, its tables are
not read by the old views, so each view is copied to the new version, with its charts and
indicator feeds, once its spec still fits the new columns. Nothing is moved or deleted: the old
view keeps reading the old version's tables, and reports keep the blocks they had.
"""

from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from . import analysis, feeds
from .models import (
    DefinitionStatus,
    MasterTableDefinition,
    TableChart,
    TableIndicatorFeed,
    TableView,
)

PERM_ADD_VIEW = "master_tables.add_tableview"


def current_version(view: TableView) -> MasterTableDefinition:
    """The published version of the view's format."""
    current = MasterTableDefinition.objects.filter(
        code=view.definition.code, status=DefinitionStatus.PUBLISHED
    ).first()
    if current is None:
        raise ValidationError({"definition": _("The format has no published version.")})
    return current


def _check(step: str, call: Any) -> None:
    try:
        call()
    except ValidationError as error:
        raise ValidationError(
            _("%(step)s does not fit the new version: %(error)s")
            % {"step": step, "error": " ".join(error.messages)}
        ) from error


@transaction.atomic
def copy_view(*, view_id: int, definition_id: int, actor: User) -> TableView:
    """Copy a view, with its active charts and feeds, to another published version of the same
    format. All or nothing: if the spec, a chart or a feed no longer fits, nothing is created."""
    view = TableView.objects.select_related("definition").get(pk=view_id)
    target = MasterTableDefinition.objects.select_related("responsible_unit").get(pk=definition_id)
    require(actor, PERM_ADD_VIEW, target.responsible_unit)
    if target.code != view.definition.code or target.pk == view.definition_id:
        raise ValidationError({"definition": _("Choose another version of the same format.")})
    if target.status != DefinitionStatus.PUBLISHED:
        raise ValidationError({"definition": _("Choose a published version.")})
    if view.copies.filter(definition=target).exists():
        raise ValidationError({"definition": _("This view was already copied to that version.")})

    copy = TableView(
        definition=target,
        name=view.name,
        description=view.description,
        spec=view.spec,
        source=view,
        created_by=actor,
    )
    _check(_("The view"), lambda: analysis.run(copy, actor, spec={**view.spec, "limit": 1}))
    copy.save()

    for chart in view.charts.filter(is_active=True):
        _check(
            _("Chart “%(title)s”") % {"title": chart.title},
            lambda chart=chart: analysis.check_chart(
                copy,
                actor,
                kind=chart.kind,
                category=chart.category,
                values=chart.values,
                series=chart.series,
            ),
        )
        TableChart.objects.create(
            view=copy,
            title=chart.title,
            kind=chart.kind,
            category=chart.category,
            values=chart.values,
            series=chart.series,
            position=chart.position,
            created_by=actor,
        )

    for feed in view.feeds.filter(is_active=True):
        fields = {
            "indicator_code": feed.indicator_code,
            "period_column": feed.period_column,
            "unit_column": feed.unit_column,
            "value_column": feed.value_column,
            "numerator_column": feed.numerator_column,
            "denominator_column": feed.denominator_column,
        }
        _check(
            _("Feed to %(code)s") % {"code": feed.indicator_code},
            lambda fields=fields: feeds.check_feed(copy, actor, fields),
        )
        TableIndicatorFeed.objects.create(view=copy, created_by=actor, **fields)

    audit.record(
        actor=actor,
        action="master_tables.view_copy",
        entity=copy,
        changes={"source": view.pk, "version": target.version},
    )
    return copy
