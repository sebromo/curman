"""Indicators fed by dataset views.

A feed maps a view's output columns to an indicator: which column holds the period, which (if
any) holds unit codes, and which hold the value or the numerator and denominator. Pushing runs
the view for the person pushing and hands each row to the indicators module, which records an
observation or a revision and keeps the indicator's history and validation rules.
"""

from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit import services as audit
from apps.identity.models import User
from apps.indicators import services as indicators
from apps.module_registry.selectors import is_enabled
from apps.organization.models import OrganizationalUnit

from . import analysis
from .models import TableIndicatorFeed, TableView

QUALITATIVE = "qualitative"
COMPONENT_TYPES = {"percentage", "rate", "ratio"}
MAX_ERRORS = 10


def _indicator(code: str) -> Any:
    definition = indicators.current_definition(code)
    if definition is None:
        raise ValidationError(
            {"indicator_code": _("%(code)s has no current published version.") % {"code": code}}
        )
    return definition


def check_feed(view: TableView, actor: User, fields: dict[str, Any]) -> None:
    """The mapped columns must exist in the view's result and fit the indicator's measurement
    type: a number value, a number numerator and denominator, or a text for qualitative ones."""
    definition = _indicator(fields.get("indicator_code", ""))
    columns = {c["code"]: c["type"] for c in analysis.run(view, actor)["columns"]}

    def need(name: str, kind: str | None = None) -> None:
        code = fields.get(name, "")
        if not code:
            raise ValidationError({name: _("Choose a column of the view's result.")})
        if code not in columns:
            raise ValidationError(
                {name: _("%(code)s is not in the view's result.") % {"code": code}}
            )
        if kind and columns[code] != kind:
            raise ValidationError(
                {name: _("%(code)s is not a number column of the view.") % {"code": code}}
            )

    need("period_column")
    if fields.get("unit_column"):
        need("unit_column")
    measurement = definition.measurement_type
    if measurement == QUALITATIVE:
        need("value_column")
    elif measurement in COMPONENT_TYPES:
        need("numerator_column", analysis.NUMBER)
        need("denominator_column", analysis.NUMBER)
    else:
        need("value_column", analysis.NUMBER)


def _number(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _row_data(feed: TableIndicatorFeed, measurement: str, row: dict[str, Any]) -> dict[str, Any]:
    source = _("Dataset view “%(view)s” (#%(id)s)") % {"view": feed.view.name, "id": feed.view_id}
    data: dict[str, Any] = {"source": source, "notes": ""}
    if measurement == QUALITATIVE:
        data["qualitative_value"] = str(row.get(feed.value_column) or "").strip()
    elif measurement in COMPONENT_TYPES:
        data["numerator"] = _number(row.get(feed.numerator_column))
        data["denominator"] = _number(row.get(feed.denominator_column))
    else:
        data["value"] = _number(row.get(feed.value_column))
    return data


def _message(error: ValidationError) -> str:
    return " ".join(error.messages)


@transaction.atomic
def push(*, feed_id: int, actor: User) -> dict[str, int]:
    """Push every row of the view to the indicator. All rows or none: one bad row (no period,
    unknown unit, missing value, or a refusal from the indicators module) rolls back the push."""
    feed = (
        TableIndicatorFeed.objects.select_for_update()
        .select_related("view__definition")
        .get(pk=feed_id)
    )
    if not feed.is_active:
        raise ValidationError(_("This feed is inactive."))
    if not is_enabled("indicators"):
        raise ValidationError(_("The indicators module is disabled."))
    definition = _indicator(feed.indicator_code)
    check_feed(
        feed.view,
        actor,
        {
            "indicator_code": feed.indicator_code,
            "period_column": feed.period_column,
            "unit_column": feed.unit_column,
            "value_column": feed.value_column,
            "numerator_column": feed.numerator_column,
            "denominator_column": feed.denominator_column,
        },
    )
    # The indicator records the whole figure: refuse a push that would leave units out.
    hidden = analysis.units_outside_scope(feed.view, actor)
    if hidden:
        raise ValidationError(
            _(
                "The view also reads tables of units you cannot see (%(units)s), so your result "
                "would be partial. Someone who can read all of them must push it."
            )
            % {"units": ", ".join(hidden[:5]) + ("…" if len(hidden) > 5 else "")}
        )
    result = analysis.run(feed.view, actor, spec={**feed.view.spec, "limit": analysis.MAX_LIMIT})
    if result["truncated"]:
        raise ValidationError(
            _("The view returns more than %(max)s rows; group it by period and unit first.")
            % {"max": analysis.MAX_LIMIT}
        )
    if not result["rows"]:
        raise ValidationError(_("The view returns no rows for your units."))

    units: dict[str, int] = {}
    if feed.unit_column:
        codes = {str(r.get(feed.unit_column) or "") for r in result["rows"]}
        units = dict(OrganizationalUnit.objects.filter(code__in=codes).values_list("code", "pk"))
    # Each period (and unit) is one observation: two rows for it would overwrite each other.
    seen: dict[tuple[str, str], int] = {}
    duplicates: list[str] = []
    for index, row in enumerate(result["rows"], start=1):
        key = (
            str(row.get(feed.period_column) or "").strip(),
            str(row.get(feed.unit_column) or "") if feed.unit_column else "",
        )
        if key in seen:
            duplicates.append(
                _("Rows %(first)s and %(row)s are both for %(key)s.")
                % {"first": seen[key], "row": index, "key": " / ".join(k for k in key if k)}
            )
        else:
            seen[key] = index
    if duplicates:
        raise ValidationError(
            [_("Group the view by period and unit so each has one row.")]
            + duplicates[:MAX_ERRORS]
        )
    counts = {"created": 0, "revised": 0, "unchanged": 0}
    errors: list[str] = []
    for index, row in enumerate(result["rows"], start=1):
        period = str(row.get(feed.period_column) or "").strip()
        unit_id: int | None = None
        try:
            if not period:
                raise ValidationError(_("The period is empty."))
            if feed.unit_column:
                code = str(row.get(feed.unit_column) or "")
                if code not in units:
                    raise ValidationError(_("Unknown unit code %(code)s.") % {"code": code})
                unit_id = units[code]
            outcome = indicators.record_or_revise(
                definition_id=definition.pk,
                period=period,
                responsible_unit_id=unit_id,
                data=_row_data(feed, definition.measurement_type, row),
                actor=actor,
            )
            counts[outcome] += 1
        except ValidationError as error:
            errors.append(
                _("Row %(row)s (%(period)s): %(error)s")
                % {"row": index, "period": period or "—", "error": _message(error)}
            )
            if len(errors) >= MAX_ERRORS:
                break
    if errors:
        raise ValidationError(errors)
    feed.last_pushed_at = timezone.now()
    feed.save(update_fields=["last_pushed_at"])
    audit.record(
        actor=actor,
        action="master_tables.feed_push",
        entity=feed,
        changes={"indicator": definition.pk, **counts},
    )
    return counts
