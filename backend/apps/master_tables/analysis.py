"""Dataset views: filter, derive, group, aggregate and sort master-table rows in PostgreSQL.

A view's `spec` is plain JSON, validated here, and translated into one ORM query over the JSONB
row values. There is no expression language and nothing is evaluated: derived columns and
filters come from a small whitelist of operations. No dataframe library is involved.

Spec (every key optional):

    {
      "statuses": ["approved"],                       # which tables to read
      "derived": [{"code": "rate", "label": "Rate", "op": "pct",
                   "args": [{"column": "passed"}, {"column": "enrolled"}]}],
      "filters": [{"column": "period", "op": "gte", "value": "2025-1"}],
      "group_by": ["period", "program"],
      "aggregates": [{"code": "students", "label": "Students", "fn": "sum",
                      "column": "enrolled"}],
      "select": ["period", "program", "students"],    # output columns, in order
      "sort": [{"column": "period", "desc": false}],
      "limit": 1000
    }

Values that do not match their column's type (rows kept "as entered" with problems) count as
empty, so a stray text never breaks a sum.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError
from django.db.models import (
    Avg,
    BooleanField,
    Case,
    CharField,
    Count,
    DateField,
    DecimalField,
    Expression,
    F,
    Func,
    Max,
    Min,
    Q,
    QuerySet,
    Sum,
    Value,
    When,
)
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Concat, ExtractMonth, ExtractYear, NullIf
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _

from apps.access_control.services import scope_q
from apps.identity.models import User

from .models import (
    ColumnType,
    MasterTableDefinition,
    MasterTableRow,
    MasterTableSnapshot,
    SnapshotStatus,
    TableView,
)

PERM_VIEW_TABLES = "master_tables.view_mastertablesnapshot"
MAX_LIMIT = 5000
DEFAULT_LIMIT = 1000
MAX_DERIVED = 20
MAX_FILTERS = 20

NUMBER, TEXT, DATE, BOOLEAN = "number", "text", "date", "boolean"
_NUMERIC_TEXT = r"^\s*-?[0-9]+(\.[0-9]+)?\s*$"
_INTEGER_TEXT = r"^\s*-?[0-9]+\s*$"
_DATE_TEXT = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
_DECIMAL = DecimalField(max_digits=38, decimal_places=10)

_TYPES = {
    ColumnType.INTEGER: NUMBER,
    ColumnType.DECIMAL: NUMBER,
    ColumnType.DATE: DATE,
    ColumnType.BOOLEAN: BOOLEAN,
    ColumnType.TEXT: TEXT,
    ColumnType.CHOICE: TEXT,
}
# Columns every view can use besides the format's own: where each row comes from.
PSEUDO = {
    "period": (TEXT, "snapshot__period"),
    "unit": (TEXT, "snapshot__unit__name"),
    "unit_code": (TEXT, "snapshot__unit__code"),
}
DERIVED_OPS = {
    # op: (argument count, argument type, result type)
    "add": (2, NUMBER, NUMBER),
    "sub": (2, NUMBER, NUMBER),
    "mul": (2, NUMBER, NUMBER),
    "div": (2, NUMBER, NUMBER),
    "pct": (2, NUMBER, NUMBER),
    "concat": (2, None, TEXT),
    "year": (1, DATE, NUMBER),
    "month": (1, DATE, NUMBER),
}
FILTER_OPS = {"eq", "ne", "lt", "lte", "gt", "gte", "contains", "in", "empty", "not_empty"}
AGGREGATES = {"count", "count_distinct", "sum", "avg", "min", "max"}


@dataclass
class OutColumn:
    code: str
    label: str
    type: str


def _err(message: str) -> ValidationError:
    return ValidationError({"spec": message})


def _list(spec: dict[str, Any], key: str, limit: int = 50) -> list[Any]:
    value = spec.get(key, [])
    if not isinstance(value, list) or len(value) > limit:
        raise _err(_("%(key)s must be a list of at most %(n)s items.") % {"key": key, "n": limit})
    return value


def _code(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise _err(_("Every column reference needs a column code."))
    return value


class _Query:
    """Builds the query for one view; `columns` maps codes to (alias, type, label)."""

    def __init__(self, definition: MasterTableDefinition, spec: dict[str, Any]) -> None:
        if not isinstance(spec, dict):
            raise _err(_("The view specification must be an object."))
        self.spec = spec
        self.definition = definition
        self.columns: dict[str, tuple[str, str, str]] = {}
        self.annotations: dict[str, Expression | F] = {}
        for code, (kind, path) in PSEUDO.items():
            alias = f"p_{code}"
            self.annotations[alias] = F(path)
            self.columns[code] = (alias, kind, code)
        for index, column in enumerate(definition.columns.all()):
            kind = _TYPES[ColumnType(column.data_type)]
            raw_alias, alias = f"r{index}", f"c{index}"
            self.annotations[raw_alias] = KeyTextTransform(column.code, "values")
            integer = column.data_type == ColumnType.INTEGER
            self.annotations[alias] = self._typed(raw_alias, kind, integer=integer)
            self.columns[column.code] = (alias, kind, column.label)

    @staticmethod
    def _typed(raw: str, kind: str, *, integer: bool = False) -> Expression | F:
        """The raw text as its column's type, or empty when it is not a valid value (draft
        tables keep values as entered, problems included)."""
        if kind == NUMBER:
            # An integer column counts only whole numbers, like entry validation does.
            pattern = _INTEGER_TEXT if integer else _NUMERIC_TEXT
            return Case(
                When(**{f"{raw}__regex": pattern}, then=Cast(F(raw), _DECIMAL)),
                default=None,
                output_field=_DECIMAL,
            )
        if kind == DATE:
            return Case(
                # The pattern alone lets 2026-02-30 through; PostgreSQL checks the calendar
                # without raising, so an impossible date is empty instead of a query error.
                When(
                    Q(**{f"{raw}__regex": _DATE_TEXT})
                    & Q(
                        Func(
                            F(raw),
                            Value("date"),
                            function="pg_input_is_valid",
                            output_field=BooleanField(),
                        )
                    ),
                    then=Cast(F(raw), DateField()),
                ),
                default=None,
                output_field=DateField(),
            )
        if kind == BOOLEAN:
            return Case(
                When(**{raw: "true"}, then=Value(True)),
                When(**{raw: "false"}, then=Value(False)),
                default=None,
                output_field=BooleanField(),
            )
        return F(raw)

    def ref(self, code: Any) -> tuple[str, str]:
        code = _code(code)
        if code not in self.columns:
            raise _err(_("Unknown column: %(code)s.") % {"code": code})
        alias, kind, _label = self.columns[code]
        return alias, kind

    def _arg(self, arg: Any, expected: str | None) -> tuple[Expression | F, str]:
        if isinstance(arg, dict) and "column" in arg:
            alias, kind = self.ref(arg["column"])
            expr: Expression | F = F(alias)
        elif isinstance(arg, dict) and "value" in arg:
            raw = arg["value"]
            if expected == NUMBER or (expected is None and isinstance(raw, int | float)):
                try:
                    number = Decimal(str(raw))
                except InvalidOperation as exc:
                    raise _err(_("%(value)s is not a number.") % {"value": raw}) from exc
                expr, kind = Value(number, output_field=_DECIMAL), NUMBER
            else:
                expr, kind = Value(str(raw), output_field=CharField()), TEXT
        else:
            raise _err(_('Each argument is {"column": code} or {"value": constant}.'))
        if expected is not None and kind != expected:
            raise _err(_("An argument has the wrong type for this operation."))
        return expr, kind

    def add_derived(self) -> None:
        for index, item in enumerate(_list(self.spec, "derived", MAX_DERIVED)):
            if not isinstance(item, dict):
                raise _err(_("Each derived column is an object."))
            code = _code(item.get("code"))
            if code in self.columns:
                raise _err(_("The column code %(code)s is already used.") % {"code": code})
            op = item.get("op")
            if op not in DERIVED_OPS:
                raise _err(_("Unknown operation: %(op)s.") % {"op": op})
            count, arg_type, result = DERIVED_OPS[op]
            args = item.get("args", [])
            if not isinstance(args, list) or len(args) != count:
                raise _err(_("%(op)s takes %(n)s arguments.") % {"op": op, "n": count})
            exprs = [self._arg(a, arg_type)[0] for a in args]
            expr: Expression
            if op == "add":
                expr = exprs[0] + exprs[1]
            elif op == "sub":
                expr = exprs[0] - exprs[1]
            elif op == "mul":
                expr = exprs[0] * exprs[1]
            elif op == "div":
                expr = exprs[0] / NullIf(exprs[1], Value(Decimal(0)))
            elif op == "pct":
                expr = exprs[0] * Value(Decimal(100)) / NullIf(exprs[1], Value(Decimal(0)))
            elif op == "concat":
                expr = Concat(
                    Cast(exprs[0], CharField()),
                    Cast(exprs[1], CharField()),
                    output_field=CharField(),
                )
            elif op == "year":
                expr = ExtractYear(exprs[0])
            else:
                expr = ExtractMonth(exprs[0])
            alias = f"d{index}"
            self.annotations[alias] = expr
            self.columns[code] = (alias, result, str(item.get("label") or code))

    def _value(self, raw: Any, kind: str) -> Any:
        if kind == NUMBER:
            try:
                return Decimal(str(raw).replace(",", "."))
            except InvalidOperation as exc:
                raise _err(_("%(value)s is not a number.") % {"value": raw}) from exc
        if kind == DATE:
            parsed = parse_date(str(raw))
            if parsed is None:
                raise _err(_("%(value)s is not a date (YYYY-MM-DD).") % {"value": raw})
            return parsed
        if kind == BOOLEAN:
            return raw in (True, "true", "1", 1)
        return str(raw)

    def filters(self) -> Q:
        q = Q()
        for item in _list(self.spec, "filters", MAX_FILTERS):
            if not isinstance(item, dict):
                raise _err(_("Each filter is an object."))
            alias, kind = self.ref(item.get("column"))
            op = item.get("op")
            if op not in FILTER_OPS:
                raise _err(_("Unknown filter: %(op)s.") % {"op": op})
            if op == "empty":
                q &= Q(**{f"{alias}__isnull": True}) | (
                    Q(**{alias: ""}) if kind == TEXT else Q(pk__in=[])
                )
                continue
            if op == "not_empty":
                q &= Q(**{f"{alias}__isnull": False}) & (~Q(**{alias: ""}) if kind == TEXT else Q())
                continue
            raw = item.get("value")
            if op == "in":
                if not isinstance(raw, list) or not raw:
                    raise _err(_("The in filter needs a list of values."))
                q &= Q(**{f"{alias}__in": [self._value(v, kind) for v in raw]})
            elif op == "contains":
                q &= Q(**{f"{alias}__icontains": str(raw)})
            elif op == "ne":
                q &= ~Q(**{alias: self._value(raw, kind)})
            else:
                lookup = "" if op == "eq" else f"__{op}"
                q &= Q(**{f"{alias}{lookup}": self._value(raw, kind)})
        return q

    def statuses(self) -> list[str]:
        statuses = self.spec.get("statuses", [SnapshotStatus.APPROVED])
        valid = set(SnapshotStatus.values)
        if not isinstance(statuses, list) or not statuses or set(statuses) - valid:
            raise _err(_("statuses must list draft, submitted and/or approved."))
        return [str(s) for s in statuses]


def _out(value: Any) -> Any:
    if isinstance(value, Decimal):
        normal = value.normalize()
        return int(normal) if normal == normal.to_integral_value() else float(normal)
    if isinstance(value, date):
        return value.isoformat()
    return value


def units_outside_scope(view: TableView, actor: User) -> list[str]:
    """Units whose tables the view reads but `actor` cannot see. A result run for `actor` leaves
    their rows out, so it is not the whole figure."""
    query = _Query(view.definition, view.spec)
    scope = scope_q(actor, PERM_VIEW_TABLES, "unit__path")
    if scope is None:
        return []
    hidden = MasterTableSnapshot.objects.filter(
        definition=view.definition, status__in=query.statuses()
    ).exclude(scope)
    return sorted(set(hidden.values_list("unit__name", flat=True)))


def run(view: TableView, actor: User, *, spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run a view (or an unsaved `spec` for it) for `actor`, who sees only rows of tables in
    their scope. Returns the output columns and rows."""
    query = _Query(view.definition, view.spec if spec is None else spec)
    query.add_derived()
    rows: QuerySet[Any] = MasterTableRow.objects.filter(
        snapshot__definition=view.definition, snapshot__status__in=query.statuses()
    )
    scope = scope_q(actor, PERM_VIEW_TABLES, "snapshot__unit__path")
    if scope is not None:
        rows = rows.filter(scope)
    rows = rows.annotate(**query.annotations).filter(query.filters())

    group_by = [_code(c) for c in _list(query.spec, "group_by", 10)]
    aggregates = _list(query.spec, "aggregates", 20)
    out: list[OutColumn] = []
    if group_by or aggregates:
        group_aliases = []
        for code in group_by:
            alias, kind = query.ref(code)
            group_aliases.append(alias)
            out.append(OutColumn(code, query.columns[code][2], kind))
        functions: dict[str, Any] = {}
        for index, item in enumerate(aggregates):
            if not isinstance(item, dict) or item.get("fn") not in AGGREGATES:
                raise _err(
                    _("Each aggregate needs fn: count, count_distinct, sum, avg, min or max.")
                )
            fn, code = item["fn"], _code(item.get("code"))
            if code in query.columns or any(c.code == code for c in out):
                raise _err(_("The column code %(code)s is already used.") % {"code": code})
            if fn == "count" and not item.get("column"):
                functions[f"a{index}"], kind = Count("pk"), NUMBER
            else:
                alias, source = query.ref(item.get("column"))
                if fn in ("sum", "avg") and source != NUMBER:
                    raise _err(_("Sum and average need a number column."))
                kind = NUMBER if fn in ("count", "count_distinct", "sum", "avg") else source
                functions[f"a{index}"] = {
                    "count": Count(alias),
                    "count_distinct": Count(alias, distinct=True),
                    "sum": Sum(alias),
                    "avg": Avg(alias),
                    "min": Min(alias),
                    "max": Max(alias),
                }[fn]
            query.columns[code] = (f"a{index}", kind, str(item.get("label") or code))
            out.append(OutColumn(code, query.columns[code][2], kind))
        result: QuerySet[Any] | None = (
            rows.values(*group_aliases).annotate(**functions) if group_aliases else None
        )
        totals = None if group_aliases else rows.aggregate(**functions)
    else:
        for code, (_alias, kind, label) in query.columns.items():
            out.append(OutColumn(code, label, kind))
        result = rows.order_by("snapshot__period", "snapshot__unit__name", "position", "pk")
        totals = None

    select = query.spec.get("select")
    if select is not None:
        wanted = [_code(c) for c in _list(query.spec, "select")]
        by_code = {c.code: c for c in out}
        missing = [c for c in wanted if c not in by_code]
        if missing:
            raise _err(_("Unknown column: %(code)s.") % {"code": missing[0]})
        out = [by_code[c] for c in wanted]
    limit = _limit(query.spec)
    if totals is not None or result is None:
        return _respond(query, out, [totals or {}], limit=1)

    ordering = []
    for item in _list(query.spec, "sort", 5):
        if not isinstance(item, dict):
            raise _err(_("Each sort entry is an object."))
        code = _code(item.get("column"))
        if code not in {c.code for c in out}:
            raise _err(_("Sort only by an output column."))
        alias = query.columns[code][0]
        ordering.append(F(alias).desc(nulls_last=True) if item.get("desc") else F(alias).asc())
    if ordering:
        result = result.order_by(*ordering)
    elif group_by:
        result = result.order_by(*[query.columns[c][0] for c in group_by])

    aliases = [query.columns[c.code][0] for c in out]
    return _respond(query, out, list(result.values(*aliases)[: limit + 1]), limit=limit)


def _limit(spec: dict[str, Any]) -> int:
    limit = spec.get("limit", DEFAULT_LIMIT)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise _err(_("limit must be between 1 and %(max)s.") % {"max": MAX_LIMIT})
    return limit


def _respond(
    query: _Query, out: list[OutColumn], fetched: list[dict[str, Any]], *, limit: int
) -> dict[str, Any]:
    aliases = [(c.code, query.columns[c.code][0]) for c in out]
    return {
        "columns": [{"code": c.code, "label": c.label, "type": c.type} for c in out],
        "rows": [{code: _out(row[alias]) for code, alias in aliases} for row in fetched[:limit]],
        "truncated": len(fetched) > limit,
    }


def check_chart(
    view: TableView, actor: User, *, kind: str, category: str, values: Any, series: str
) -> None:
    """A chart may only use its view's output columns; plotted values must be numbers."""
    columns = {c["code"]: c["type"] for c in run(view, actor)["columns"]}
    if category not in columns:
        raise ValidationError({"category": _("Choose a column of the view's result.")})
    if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
        raise ValidationError({"values": _("Choose at least one column to plot.")})
    for code in values:
        if columns.get(code) != NUMBER:
            raise ValidationError(
                {"values": _("%(code)s is not a number column of the view.") % {"code": code}}
            )
    if series and series not in columns:
        raise ValidationError({"series": _("Choose a column of the view's result.")})
    if kind in ("pie", "donut") and (len(values) != 1 or series):
        raise ValidationError({"values": _("Pie and donut charts plot exactly one column.")})
    if series and len(values) != 1:
        raise ValidationError({"series": _("Split into series only when plotting one column.")})
