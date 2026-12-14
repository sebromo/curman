"""Dataset views: typed reads from JSONB, derived columns, filters, grouping, scope."""

from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError

from apps.identity.models import User
from apps.master_tables import analysis, services
from apps.master_tables.models import (
    MasterTableColumn,
    MasterTableDefinition,
    MasterTableSnapshot,
    TableView,
)
from apps.organization.models import OrganizationalUnit

from .test_master_tables import PERMS

pytestmark = pytest.mark.django_db


@pytest.fixture
def definition(admin: User, faculty: OrganizationalUnit) -> MasterTableDefinition:
    d = MasterTableDefinition.objects.create(
        code="matricula", name="Matrícula", responsible_unit=faculty, created_by=admin
    )
    for position, (code, kind) in enumerate(
        [
            ("program", "text"),
            ("enrolled", "integer"),
            ("passed", "decimal"),
            ("start", "date"),
            ("active", "boolean"),
        ]
    ):
        MasterTableColumn.objects.create(
            definition=d,
            code=code,
            label=code.title(),
            data_type=kind,
            required=False,
            position=position,
        )
    return services.publish_definition(definition_id=d.pk, actor=admin)


def _table(
    definition: MasterTableDefinition,
    unit: OrganizationalUnit,
    period: str,
    rows: list[dict[str, Any]],
    actor: User,
    status: str = "approved",
) -> MasterTableSnapshot:
    snapshot = services.create_snapshot(
        data={"definition": definition, "period": period, "unit": unit}, actor=actor
    )
    services.replace_rows(snapshot_id=snapshot.pk, rows=rows, actor=actor)
    MasterTableSnapshot.objects.filter(pk=snapshot.pk).update(status=status)
    return snapshot


@pytest.fixture
def lab(
    make_unit: Callable[..., OrganizationalUnit], faculty: OrganizationalUnit
) -> OrganizationalUnit:
    return make_unit("LAB", faculty)


@pytest.fixture
def data(
    definition: MasterTableDefinition,
    admin: User,
    dept: OrganizationalUnit,
    lab: OrganizationalUnit,
) -> None:
    _table(
        definition,
        dept,
        "2025-2",
        [
            {
                "program": "Math",
                "enrolled": 40,
                "passed": 30,
                "start": "2025-08-01",
                "active": "true",
            },
            {"program": "Physics", "enrolled": 20, "passed": 10, "start": "2025-08-15"},
        ],
        admin,
    )
    _table(
        definition,
        dept,
        "2026-1",
        [
            {"program": "Math", "enrolled": 50, "passed": 45, "start": "2026-02-01"},
            # Kept "as entered" with problems: must count as empty, not break the sum.
            {"program": "Physics", "enrolled": "many", "passed": 0},
        ],
        admin,
    )
    _table(definition, lab, "2026-1", [{"program": "Art", "enrolled": 5}], admin)
    _table(definition, dept, "2026-2", [{"program": "Math", "enrolled": 999}], admin, "draft")


def _view(definition: MasterTableDefinition, admin: User, **spec: Any) -> TableView:
    return TableView(definition=definition, name="v", spec=spec, created_by=admin)


def test_rows_are_typed_and_include_where_they_come_from(
    definition: MasterTableDefinition, admin: User, data: None
) -> None:
    result = analysis.run(_view(definition, admin), admin)
    types = {c["code"]: c["type"] for c in result["columns"]}
    assert types == {
        "period": "text",
        "unit": "text",
        "unit_code": "text",
        "program": "text",
        "enrolled": "number",
        "passed": "number",
        "start": "date",
        "active": "boolean",
    }
    assert len(result["rows"]) == 5  # the draft table is left out by default
    first = result["rows"][0]
    assert first["period"] == "2025-2" and first["unit_code"] == "DEP"
    assert first["enrolled"] == 40 and first["start"] == "2025-08-01" and first["active"] is True
    bad = next(r for r in result["rows"] if r["period"] == "2026-1" and r["program"] == "Physics")
    assert bad["enrolled"] is None


def test_group_and_aggregate_with_derived_rate(
    definition: MasterTableDefinition, admin: User, data: None
) -> None:
    view = _view(
        definition,
        admin,
        derived=[
            {
                "code": "rate",
                "label": "Pass rate",
                "op": "pct",
                "args": [{"column": "passed"}, {"column": "enrolled"}],
            }
        ],
        filters=[{"column": "unit_code", "op": "eq", "value": "DEP"}],
        group_by=["period"],
        aggregates=[
            {"code": "students", "fn": "sum", "column": "enrolled"},
            {"code": "avg_rate", "fn": "avg", "column": "rate"},
            {"code": "programs", "fn": "count_distinct", "column": "program"},
            {"code": "rows", "fn": "count"},
        ],
    )
    result = analysis.run(view, admin)
    assert [c["code"] for c in result["columns"]] == [
        "period",
        "students",
        "avg_rate",
        "programs",
        "rows",
    ]
    assert result["rows"] == [
        {"period": "2025-2", "students": 60, "avg_rate": 62.5, "programs": 2, "rows": 2},
        {"period": "2026-1", "students": 50, "avg_rate": 90, "programs": 2, "rows": 2},
    ]


def test_whole_table_totals_statuses_sort_select_and_limit(
    definition: MasterTableDefinition, admin: User, data: None
) -> None:
    totals = analysis.run(
        _view(
            definition,
            admin,
            statuses=["approved", "draft"],
            aggregates=[{"code": "students", "fn": "sum", "column": "enrolled"}],
        ),
        admin,
    )
    assert totals["rows"] == [{"students": 40 + 20 + 50 + 5 + 999}]

    top = analysis.run(
        _view(
            definition,
            admin,
            select=["program", "enrolled"],
            sort=[{"column": "enrolled", "desc": True}],
            limit=2,
        ),
        admin,
    )
    assert top["rows"] == [{"program": "Math", "enrolled": 50}, {"program": "Math", "enrolled": 40}]
    assert top["truncated"] is True


@pytest.mark.parametrize(
    ("flt", "programs"),
    [
        (
            {"column": "program", "op": "in", "value": ["Art", "Physics"]},
            ["Physics", "Physics", "Art"],
        ),
        ({"column": "enrolled", "op": "gte", "value": "40"}, ["Math", "Math"]),
        ({"column": "start", "op": "lt", "value": "2026-01-01"}, ["Math", "Physics"]),
        ({"column": "enrolled", "op": "empty"}, ["Physics"]),
        ({"column": "program", "op": "contains", "value": "ys"}, ["Physics", "Physics"]),
        ({"column": "program", "op": "ne", "value": "Math"}, ["Physics", "Physics", "Art"]),
        ({"column": "active", "op": "eq", "value": True}, ["Math"]),
    ],
)
def test_filters(
    definition: MasterTableDefinition,
    admin: User,
    data: None,
    flt: dict[str, Any],
    programs: list[str],
) -> None:
    result = analysis.run(_view(definition, admin, filters=[flt]), admin)
    assert [r["program"] for r in result["rows"]] == programs


def test_derived_operations(definition: MasterTableDefinition, admin: User, data: None) -> None:
    view = _view(
        definition,
        admin,
        derived=[
            {"code": "failed", "op": "sub", "args": [{"column": "enrolled"}, {"column": "passed"}]},
            {"code": "half", "op": "div", "args": [{"column": "enrolled"}, {"value": 2}]},
            {"code": "zero", "op": "div", "args": [{"column": "enrolled"}, {"value": 0}]},
            {"code": "year", "op": "year", "args": [{"column": "start"}]},
            {"code": "tag", "op": "concat", "args": [{"column": "program"}, {"value": "-x"}]},
        ],
        select=["failed", "half", "zero", "year", "tag"],
        limit=1,
    )
    assert analysis.run(view, admin)["rows"] == [
        {"failed": 10, "half": 20, "zero": None, "year": 2025, "tag": "Math-x"}
    ]


def test_readers_only_see_rows_of_tables_in_their_scope(
    definition: MasterTableDefinition,
    admin: User,
    data: None,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    lab: OrganizationalUnit,
) -> None:
    reader = make_user("reader")
    grant(reader, PERMS, lab)
    result = analysis.run(_view(definition, admin), reader)
    assert [r["program"] for r in result["rows"]] == ["Art"]
    nobody = make_user("nobody")
    assert analysis.run(_view(definition, admin), nobody)["rows"] == []


@pytest.mark.parametrize(
    "spec",
    [
        {"filters": [{"column": "nope", "op": "eq", "value": 1}]},
        {"filters": [{"column": "enrolled", "op": "regex", "value": ".*"}]},
        {"filters": [{"column": "enrolled", "op": "gt", "value": "abc"}]},
        {"filters": [{"column": "start", "op": "gt", "value": "yesterday"}]},
        {"derived": [{"code": "x", "op": "eval", "args": []}]},
        {"derived": [{"code": "program", "op": "add", "args": [{"value": 1}, {"value": 2}]}]},
        {"derived": [{"code": "x", "op": "add", "args": [{"column": "program"}, {"value": 1}]}]},
        {"aggregates": [{"code": "x", "fn": "sum", "column": "program"}]},
        {"aggregates": [{"code": "x", "fn": "median", "column": "enrolled"}]},
        {"group_by": ["nope"]},
        {"select": ["nope"]},
        {"sort": [{"column": "nope"}]},
        {"statuses": ["published"]},
        {"limit": 0},
        {"limit": analysis.MAX_LIMIT + 1},
        {"filters": "period = 1"},
    ],
)
def test_invalid_specs_are_refused(
    definition: MasterTableDefinition, admin: User, spec: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        analysis.run(_view(definition, admin, **spec), admin)


# --- API -----------------------------------------------------------------------------------

VIEW_PERMS = [
    "master_tables.view_tableview",
    "master_tables.add_tableview",
    "master_tables.change_tableview",
    "master_tables.view_mastertablesnapshot",
]
URL = "/api/v1/master-tables/views/"
BY_PERIOD = {
    "group_by": ["period"],
    "aggregates": [{"code": "students", "fn": "sum", "column": "enrolled"}],
}


def test_api_saves_a_view_and_returns_results_in_the_readers_scope(
    definition: MasterTableDefinition,
    data: None,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., Any],
    faculty: OrganizationalUnit,
    lab: OrganizationalUnit,
) -> None:
    author = make_user("author")
    grant(author, VIEW_PERMS, faculty)
    created = client_for(author).post(
        URL,
        {"definition": definition.pk, "name": "Students per period", "spec": BY_PERIOD},
        format="json",
    )
    assert created.status_code == 201, created.content
    view_id = created.json()["id"]
    assert TableView.objects.get(pk=view_id).created_by == author

    results = client_for(author).get(f"{URL}{view_id}/results/").json()
    assert results["rows"] == [
        {"period": "2025-2", "students": 60},
        {"period": "2026-1", "students": 55},
    ]

    lab_reader = make_user("lab-reader")
    grant(lab_reader, VIEW_PERMS, lab)
    # The view belongs to the faculty format, outside the lab reader's scope.
    assert client_for(lab_reader).get(f"{URL}{view_id}/results/").status_code == 404


def test_api_refuses_invalid_specs_and_moving_formats(
    definition: MasterTableDefinition, admin: User, client_for: Callable[..., Any]
) -> None:
    client = client_for(admin)
    bad = client.post(
        URL,
        {"definition": definition.pk, "name": "x", "spec": {"group_by": ["nope"]}},
        format="json",
    )
    assert bad.status_code == 400
    assert "spec" in bad.json()
    view = client.post(URL, {"definition": definition.pk, "name": "x"}, format="json").json()
    other = MasterTableDefinition.objects.create(
        code="otro", name="Otro", responsible_unit=definition.responsible_unit, created_by=admin
    )
    moved = client.patch(f"{URL}{view['id']}/", {"definition": other.pk}, format="json")
    assert moved.status_code == 400


def test_api_preview_runs_unsaved_specs_within_scope(
    definition: MasterTableDefinition,
    data: None,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., Any],
    other_faculty: OrganizationalUnit,
    admin: User,
) -> None:
    ok = client_for(admin).post(
        f"{URL}preview/", {"definition": definition.pk, "spec": BY_PERIOD}, format="json"
    )
    assert ok.status_code == 200
    assert ok.json()["columns"][1] == {"code": "students", "label": "students", "type": "number"}

    outsider = make_user("outsider")
    grant(outsider, VIEW_PERMS, other_faculty)
    refused = client_for(outsider).post(
        f"{URL}preview/", {"definition": definition.pk, "spec": BY_PERIOD}, format="json"
    )
    assert refused.status_code == 403
    nobody = make_user("nobody")
    assert client_for(nobody).get(URL).status_code == 403


def test_values_kept_as_entered_never_break_a_view(
    definition: MasterTableDefinition, admin: User, dept: OrganizationalUnit
) -> None:
    """A draft keeps invalid values as entered. Views read them as empty: an impossible date
    must not fail the query, and an integer column counts only whole numbers."""
    _table(
        definition,
        dept,
        "2027-1",
        [
            {"program": "A", "enrolled": "12.5", "passed": "1e3", "start": "2026-02-30"},
            {"program": "B", "enrolled": "7", "passed": "NaN", "start": "2026-19-45"},
        ],
        admin,
        status="draft",
    )
    view = _view(definition, admin)
    result = analysis.run(view, admin, spec={**view.spec, "statuses": ["draft"]})
    rows = {r["program"]: r for r in result["rows"]}
    assert rows["A"]["start"] is None and rows["B"]["start"] is None
    assert rows["A"]["enrolled"] is None and rows["B"]["enrolled"] == 7
    # 1e3 is stored as 1000 on entry; NaN is kept as entered and reads as empty.
    assert rows["A"]["passed"] == 1000 and rows["B"]["passed"] is None


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-inf", "sNaN"])
def test_decimal_columns_refuse_non_finite_values(
    definition: MasterTableDefinition, raw: str
) -> None:
    column = definition.columns.get(code="passed")
    value, error = services._clean_value(column, raw)
    assert value is None and error


def test_decimal_exponents_are_stored_as_plain_numbers(
    definition: MasterTableDefinition,
) -> None:
    column = definition.columns.get(code="passed")
    assert services._clean_value(column, "1e3") == ("1000", None)
    assert services._clean_value(column, "2,5") == ("2.5", None)


def test_impossible_dates_are_refused_on_entry(definition: MasterTableDefinition) -> None:
    column = definition.columns.get(code="start")
    value, error = services._clean_value(column, "2026-02-30")
    assert value is None and error and "AAAA-MM-DD" in error
