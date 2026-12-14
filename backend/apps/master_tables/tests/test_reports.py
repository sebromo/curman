"""Reports built from dataset views: blocks, scoped rendering and export."""

import io
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.master_tables.models import (
    DatasetReport,
    MasterTableDefinition,
    ReportBlock,
    TableChart,
    TableView,
)
from apps.organization.models import OrganizationalUnit

from .test_views_analysis import VIEW_PERMS, data, definition, lab  # noqa: F401

pytestmark = pytest.mark.django_db

REPORTS = "/api/v1/master-tables/reports/"
BLOCKS = "/api/v1/master-tables/report-blocks/"
REPORT_PERMS = [
    *VIEW_PERMS,
    "master_tables.view_tablechart",
    "master_tables.view_datasetreport",
    "master_tables.add_datasetreport",
    "master_tables.change_datasetreport",
]


@pytest.fixture
def view(definition: MasterTableDefinition, admin: User) -> TableView:  # noqa: F811
    return TableView.objects.create(
        definition=definition,
        name="Students per period",
        created_by=admin,
        spec={
            "group_by": ["period"],
            "aggregates": [{"code": "students", "fn": "sum", "column": "enrolled"}],
        },
    )


@pytest.fixture
def chart(view: TableView, admin: User) -> TableChart:
    return TableChart.objects.create(
        view=view, title="Students", category="period", values=["students"], created_by=admin
    )


@pytest.fixture
def author(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("author")
    grant(user, REPORT_PERMS, faculty)
    return user


def _report(client: APIClient, unit: OrganizationalUnit) -> int:
    created = client.post(
        REPORTS, {"title": "Enrolment", "responsible_unit": unit.pk}, format="json"
    )
    assert created.status_code == 201, created.content
    return int(created.json()["id"])


def test_report_renders_text_tables_and_charts_for_the_reader(
    view: TableView,
    chart: TableChart,
    data: None,  # noqa: F811
    author: User,
    faculty: OrganizationalUnit,
    lab: OrganizationalUnit,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    client = client_for(author)
    report_id = _report(client, faculty)
    for body in (
        {"kind": "text", "heading": "Summary", "text": "Enrolment grew.", "position": 1},
        {"kind": "table", "view": view.pk, "position": 2},
        {"kind": "chart", "chart": chart.pk, "position": 3},
    ):
        response = client.post(BLOCKS, {"report": report_id, **body}, format="json")
        assert response.status_code == 201, response.content

    rendered = client.get(f"{REPORTS}{report_id}/render/").json()
    kinds = [b["kind"] for b in rendered["blocks"]]
    assert kinds == ["text", "table", "chart"]
    table = rendered["blocks"][1]["result"]
    assert {"period": "2026-1", "students": 55} in table["rows"]  # 50 (dept) + 5 (lab)
    assert rendered["blocks"][2]["chart"]["title"] == "Students"

    # A reader of the lab only sees the lab's rows in the same report... if they can open it.
    lab_reader = make_user("lab")
    grant(lab_reader, REPORT_PERMS, lab)
    assert client_for(lab_reader).get(f"{REPORTS}{report_id}/render/").status_code == 404

    workbook = load_workbook(io.BytesIO(client.get(f"{REPORTS}{report_id}/export/").content))
    assert len(workbook.sheetnames) == 2


def test_lab_report_shows_only_lab_rows(
    view: TableView,
    data: None,  # noqa: F811
    lab: OrganizationalUnit,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
    admin: User,
) -> None:
    report = DatasetReport.objects.create(title="Lab", responsible_unit=lab, created_by=admin)
    ReportBlock.objects.create(report=report, kind="table", view=view)
    lab_reader = make_user("lab")
    grant(lab_reader, REPORT_PERMS, lab)
    rendered = client_for(lab_reader).get(f"{REPORTS}{report.pk}/render/").json()
    assert rendered["blocks"][0]["result"]["rows"] == [{"period": "2026-1", "students": 5}]


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "text", "text": ""},
        {"kind": "table"},
        {"kind": "chart"},
        {"kind": "text", "text": "x", "view": "VIEW"},
    ],
)
def test_blocks_must_match_their_kind(
    body: dict[str, Any],
    view: TableView,
    author: User,
    faculty: OrganizationalUnit,
    client_for: Callable[..., APIClient],
) -> None:
    client = client_for(author)
    report_id = _report(client, faculty)
    payload = {k: (view.pk if v == "VIEW" else v) for k, v in body.items()}
    response = client.post(BLOCKS, {"report": report_id, **payload}, format="json")
    assert response.status_code == 400, response.content


def test_blocks_cannot_show_views_the_author_cannot_read(
    view: TableView,
    faculty: OrganizationalUnit,
    lab: OrganizationalUnit,  # noqa: F811
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    lab_author = make_user("lab-author")
    grant(lab_author, REPORT_PERMS, lab)
    client = client_for(lab_author)
    report_id = _report(client, lab)
    response = client.post(
        BLOCKS, {"report": report_id, "kind": "table", "view": view.pk}, format="json"
    )
    assert response.status_code == 400, response.content


def test_blocks_are_edited_with_the_reports_permission(
    view: TableView,
    author: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    report_id = _report(client_for(author), faculty)
    block = client_for(author).post(
        BLOCKS, {"report": report_id, "kind": "text", "text": "Hello"}, format="json"
    )
    reader = make_user("reader")
    grant(reader, ["master_tables.view_datasetreport"], faculty)
    reader_client = client_for(reader)
    assert reader_client.get(f"{BLOCKS}?report={report_id}").status_code == 200
    assert reader_client.delete(f"{BLOCKS}{block.json()['id']}/").status_code == 403
    assert client_for(author).delete(f"{BLOCKS}{block.json()['id']}/").status_code == 204
    assert not ReportBlock.objects.filter(report_id=report_id).exists()


def test_reorder_saves_the_whole_order_at_once(
    author: User,
    faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    client = client_for(author)
    report_id = _report(client, faculty)
    ids = [
        client.post(
            BLOCKS, {"report": report_id, "kind": "text", "text": text}, format="json"
        ).json()["id"]
        for text in ("one", "two", "three")
    ]
    url = f"{REPORTS}{report_id}/reorder/"

    res = client.post(url, {"blocks": [ids[2], ids[0], ids[1]]}, format="json")
    assert res.status_code == 200, res.content
    assert [b["text"] for b in res.json()["blocks"]] == ["three", "one", "two"]

    # A list that leaves out a block, or names one twice, changes nothing.
    for wrong in ([ids[0], ids[1]], [ids[0], ids[0], ids[1]]):
        assert client.post(url, {"blocks": wrong}, format="json").status_code == 400
    order = ReportBlock.objects.filter(report_id=report_id).order_by("position")
    assert list(order.values_list("text", flat=True)) == ["three", "one", "two"]

    reader = make_user("reader")
    grant(reader, ["master_tables.view_datasetreport"], faculty)
    assert client_for(reader).post(url, {"blocks": ids}, format="json").status_code == 403


ISSUED = "/api/v1/master-tables/issued-reports/"


def test_issued_report_stays_as_issued(
    view: TableView,
    chart: TableChart,
    data: None,  # noqa: F811
    author: User,
    admin: User,
    faculty: OrganizationalUnit,
    dept: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[..., APIClient],
) -> None:
    from apps.master_tables.models import IssuedReport

    grant(author, ["master_tables.issue_datasetreport"], faculty)
    client = client_for(author)
    report_id = _report(client, faculty)
    client.post(BLOCKS, {"report": report_id, "kind": "table", "view": view.pk}, format="json")
    client.post(BLOCKS, {"report": report_id, "kind": "chart", "chart": chart.pk}, format="json")

    res = client.post(f"{REPORTS}{report_id}/issue/", {"note": "CNA 2027"}, format="json")
    assert res.status_code == 201, res.content
    issued = res.json()
    assert issued["note"] == "CNA 2027" and issued["issued_by_username"] == "author"
    before = issued["content"]["blocks"][0]["result"]["rows"]
    assert {"period": "2026-1", "students": 55} in before
    (source,) = issued["sources"]
    assert source["spec"] == view.spec and source["charts"][0]["title"] == "Students"

    # Editing the view changes the live report but not the issued copy.
    view.spec = {**view.spec, "aggregates": [{"code": "students", "fn": "count"}]}
    view.save()
    live = client.get(f"{REPORTS}{report_id}/render/").json()["blocks"][0]["result"]["rows"]
    assert live != before
    again = client.get(f"{ISSUED}{issued['id']}/").json()
    assert again["content"]["blocks"][0]["result"]["rows"] == before
    assert again["sources"][0]["spec"]["aggregates"][0]["fn"] == "sum"

    listed = client.get(f"{ISSUED}?report={report_id}").json()["results"]
    assert [i["id"] for i in listed] == [issued["id"]] and "content" not in listed[0]
    export = client.get(f"{ISSUED}{issued['id']}/export/")
    assert export.status_code == 200
    assert len(load_workbook(io.BytesIO(export.content)).sheetnames) == 2

    # Issued copies are never changed or deleted.
    copy = IssuedReport.objects.get(pk=issued["id"])
    with pytest.raises(ValidationError):
        copy.save()
    with pytest.raises(ValidationError):
        copy.delete()
    assert client.delete(f"{ISSUED}{issued['id']}/").status_code in (403, 405)

    # Issuing needs its own permission, and the whole figure.
    editor = make_user("editor")
    grant(editor, REPORT_PERMS, faculty)
    assert client_for(editor).post(f"{REPORTS}{report_id}/issue/").status_code == 403
    partial = make_user("partial")
    grant(partial, [*REPORT_PERMS, "master_tables.issue_datasetreport"], dept)
    dept_report = DatasetReport.objects.create(
        title="Dept", responsible_unit=dept, created_by=admin
    )
    ReportBlock.objects.create(report=dept_report, kind="table", view=view)
    res = client_for(partial).post(f"{REPORTS}{dept_report.pk}/issue/")
    assert res.status_code == 400 and "LAB" in str(res.json())
