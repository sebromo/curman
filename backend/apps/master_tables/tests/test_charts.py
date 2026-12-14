"""Charts of dataset views: validation against the view's output and scoped data."""

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.master_tables.models import MasterTableDefinition, TableChart, TableView
from apps.organization.models import OrganizationalUnit

from .test_views_analysis import VIEW_PERMS, data, definition, lab  # noqa: F401

pytestmark = pytest.mark.django_db

URL = "/api/v1/master-tables/charts/"
CHART_PERMS = [
    *VIEW_PERMS,
    "master_tables.view_tablechart",
    "master_tables.add_tablechart",
    "master_tables.change_tablechart",
]


@pytest.fixture
def view(definition: MasterTableDefinition, admin: User) -> TableView:  # noqa: F811
    return TableView.objects.create(
        definition=definition,
        name="By period",
        created_by=admin,
        spec={
            "group_by": ["period", "program"],
            "aggregates": [
                {"code": "students", "label": "Students", "fn": "sum", "column": "enrolled"},
                {"code": "approved", "fn": "sum", "column": "passed"},
            ],
        },
    )


def _post(client: APIClient, view: TableView, **body: Any) -> Any:
    payload = {"view": view.pk, "title": "Students", "category": "period", "values": ["students"]}
    return client.post(URL, {**payload, **body}, format="json")


def test_chart_is_saved_and_serves_the_view_result(
    view: TableView,
    data: None,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    lab: OrganizationalUnit,  # noqa: F811
    client_for: Callable[..., APIClient],
) -> None:
    author = make_user("author")
    grant(author, CHART_PERMS, faculty)
    created = _post(client_for(author), view, kind="grouped_bar", series="program")
    assert created.status_code == 201, created.content
    chart = TableChart.objects.get(pk=created.json()["id"])
    assert chart.created_by == author

    result = client_for(author).get(f"{URL}{chart.pk}/data/").json()
    assert {"period": "2026-1", "program": "Art", "students": 5, "approved": None} in result["rows"]

    lab_reader = make_user("lab")
    grant(lab_reader, CHART_PERMS, lab)
    assert client_for(lab_reader).get(f"{URL}{chart.pk}/data/").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"category": "nope"},
        {"values": []},
        {"values": ["program"]},
        {"values": ["nope"]},
        {"series": "nope"},
        {"kind": "pie", "values": ["students", "approved"]},
        {"kind": "donut", "series": "program"},
        {"values": ["students", "approved"], "series": "program"},
        {"kind": "radar"},
    ],
)
def test_invalid_charts_are_refused(
    view: TableView, admin: User, client_for: Callable[..., APIClient], body: dict[str, Any]
) -> None:
    assert _post(client_for(admin), view, **body).status_code == 400


def test_chart_cannot_move_to_another_view(
    view: TableView, admin: User, client_for: Callable[..., APIClient]
) -> None:
    client = client_for(admin)
    chart = _post(client, view).json()
    other = TableView.objects.create(
        definition=view.definition, name="Other", created_by=admin, spec=view.spec
    )
    moved = client.patch(f"{URL}{chart['id']}/", {"view": other.pk}, format="json")
    assert moved.status_code == 400
    renamed = client.patch(f"{URL}{chart['id']}/", {"title": "Enrolment"}, format="json")
    assert renamed.status_code == 200
