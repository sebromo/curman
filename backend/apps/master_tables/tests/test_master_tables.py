"""Master tables: versioned formats, validated filling, separation of duties and exports."""

import io
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.master_tables import services
from apps.master_tables.models import (
    MasterTableColumn,
    MasterTableDefinition,
    SnapshotStatus,
)
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db

PERMS = [
    "master_tables.view_mastertabledefinition",
    "master_tables.add_mastertabledefinition",
    "master_tables.change_mastertabledefinition",
    "master_tables.publish_mastertabledefinition",
    "master_tables.view_mastertablesnapshot",
    "master_tables.add_mastertablesnapshot",
    "master_tables.change_mastertablesnapshot",
]


@pytest.fixture
def editor(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("mt-editor")
    grant(user, PERMS, faculty)
    return user


@pytest.fixture
def approver(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("mt-approver")
    grant(
        user,
        ["master_tables.view_mastertablesnapshot", "master_tables.approve_mastertablesnapshot"],
        faculty,
    )
    return user


def _format(unit: OrganizationalUnit, actor: User) -> MasterTableDefinition:
    definition = MasterTableDefinition.objects.create(
        code="docentes", name="Profesores", responsible_unit=unit, created_by=actor
    )
    MasterTableColumn.objects.create(
        definition=definition, code="doc", label="Documento", data_type="text", is_key=True
    )
    MasterTableColumn.objects.create(
        definition=definition,
        code="dedicacion",
        label="Dedicación",
        data_type="choice",
        choices=["TC", "MT", "HC"],
    )
    MasterTableColumn.objects.create(
        definition=definition, code="horas", label="Horas", data_type="integer", min_value=0
    )
    return services.publish_definition(definition_id=definition.pk, actor=actor)


def test_published_format_is_frozen_and_versioned(
    editor: User, faculty: OrganizationalUnit
) -> None:
    definition = _format(faculty, editor)
    with pytest.raises(ValidationError):
        MasterTableColumn.objects.create(
            definition=definition, code="x", label="X", data_type="text"
        )
    draft = services.new_version(definition_id=definition.pk, actor=editor)
    assert draft.version == 2 and draft.columns.count() == 3
    services.publish_definition(definition_id=draft.pk, actor=editor)
    definition.refresh_from_db()
    assert definition.status == "retired"


def test_fill_check_submit_approve(
    editor: User, approver: User, faculty: OrganizationalUnit
) -> None:
    definition = _format(faculty, editor)
    snapshot = services.create_snapshot(
        data={"definition": definition, "period": "2025-2", "unit": faculty}, actor=editor
    )
    report = services.replace_rows(
        snapshot_id=snapshot.pk,
        rows=[
            {"doc": "1", "dedicacion": "TC", "horas": "40"},
            {"doc": "1", "dedicacion": "XX", "horas": "-1"},
        ],
        actor=editor,
    )
    assert report["problems"][0]["row"] == 2
    assert set(report["problems"][0]["messages"]) == {"dedicacion", "horas", "_key"}
    with pytest.raises(ValidationError):
        services.submit(snapshot_id=snapshot.pk, actor=editor)
    services.replace_rows(
        snapshot_id=snapshot.pk,
        rows=[
            {"doc": "1", "dedicacion": "TC", "horas": "40"},
            {"doc": "2", "dedicacion": "HC", "horas": "8"},
        ],
        actor=editor,
    )
    services.submit(snapshot_id=snapshot.pk, actor=editor)
    with pytest.raises(ValidationError):
        services.replace_rows(snapshot_id=snapshot.pk, rows=[], actor=editor)
    with pytest.raises(ValidationError):
        services.review(snapshot_id=snapshot.pk, approve=False, actor=approver)
    approved = services.review(snapshot_id=snapshot.pk, approve=True, actor=approver)
    assert approved.status == SnapshotStatus.APPROVED
    from apps.master_tables.views import SnapshotSerializer

    assert SnapshotSerializer(approved).data["reviewed"] is True
    with pytest.raises(ValidationError):
        snapshot.rows.first().delete()  # type: ignore[union-attr]


def test_format_without_approval_finalizes_on_submit(
    editor: User, faculty: OrganizationalUnit, client_for: Callable[[User | None], APIClient]
) -> None:
    draft = MasterTableDefinition.objects.create(
        code="aulas", name="Aulas", responsible_unit=faculty, created_by=editor
    )
    client = client_for(editor)
    res = client.patch(
        f"/api/v1/master-tables/definitions/{draft.pk}/",
        {"requires_approval": False},
        format="json",
    )
    assert res.status_code == 200 and res.json()["requires_approval"] is False
    MasterTableColumn.objects.create(definition=draft, code="aula", label="Aula", data_type="text")
    definition = services.publish_definition(definition_id=draft.pk, actor=editor)
    # A published format keeps its workflow; a new version carries it over.
    res = client.patch(
        f"/api/v1/master-tables/definitions/{definition.pk}/",
        {"requires_approval": True},
        format="json",
    )
    assert res.status_code == 400
    assert not services.new_version(definition_id=definition.pk, actor=editor).requires_approval

    snapshot = services.create_snapshot(
        data={"definition": definition, "period": "2026-1", "unit": faculty}, actor=editor
    )
    services.replace_rows(snapshot_id=snapshot.pk, rows=[{"aula": "A-101"}], actor=editor)
    final = services.submit(snapshot_id=snapshot.pk, actor=editor)
    assert final.status == SnapshotStatus.APPROVED
    assert final.submitted_by == editor and final.approved_by == editor
    assert final.approved_at is not None
    with pytest.raises(ValidationError):
        services.replace_rows(snapshot_id=snapshot.pk, rows=[], actor=editor)
    shown = client.get(f"/api/v1/master-tables/tables/{snapshot.pk}/").json()
    assert shown["status"] == "approved" and shown["reviewed"] is False


def test_api_scope_and_exports(
    editor: User,
    faculty: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    client_for: Callable[[User | None], APIClient],
) -> None:
    definition = _format(faculty, editor)
    client = client_for(editor)
    res = client.post(
        "/api/v1/master-tables/tables/",
        {"definition": definition.pk, "period": "2025", "unit": faculty.pk},
        format="json",
    )
    assert res.status_code == 201, res.content
    sid = res.json()["id"]
    res = client.put(
        f"/api/v1/master-tables/tables/{sid}/rows/",
        {"rows": [{"doc": "=cmd()", "dedicacion": "TC", "horas": 10}]},
        format="json",
    )
    assert res.status_code == 200, res.content
    assert res.json()["completeness"] == 100.0
    csv = client.get(f"/api/v1/master-tables/tables/{sid}/export/")
    assert csv.status_code == 200 and b"'=cmd()" in csv.content
    xlsx = client.get(f"/api/v1/master-tables/tables/{sid}/export/?as=xlsx")
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(xlsx.content)).active
    assert sheet is not None and sheet["A1"].value == "Documento"
    outsider = make_user("mt-out")
    grant(outsider, PERMS, other_faculty)
    other = client_for(outsider)
    assert other.get(f"/api/v1/master-tables/tables/{sid}/").status_code == 404
    res = other.post(
        "/api/v1/master-tables/tables/",
        {"definition": definition.pk, "period": "2026", "unit": faculty.pk},
        format="json",
    )
    assert res.status_code == 403


def test_table_list_query_count_does_not_grow_with_rows(
    editor: User, faculty: OrganizationalUnit
) -> None:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    definition = _format(faculty, editor)
    client = APIClient()
    client.force_authenticate(editor)

    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            response = client.get("/api/v1/master-tables/tables/")
        assert response.status_code == 200
        return len(ctx.captured_queries)

    services.create_snapshot(
        data={"definition": definition, "period": "2025-1", "unit": faculty}, actor=editor
    )
    one = count()
    for period in ("2025-2", "2026-1", "2026-2", "2027-1"):
        services.create_snapshot(
            data={"definition": definition, "period": period, "unit": faculty}, actor=editor
        )
    assert count() == one
