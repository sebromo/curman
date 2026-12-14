"""File import into master tables: formats, mapping, preview, replace/append and permissions."""

import datetime
import io
import json
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.master_tables import imports, services
from apps.master_tables.models import (
    MasterTableColumn,
    MasterTableDefinition,
    MasterTableSnapshot,
)
from apps.organization.models import OrganizationalUnit

from .test_master_tables import PERMS, _format

pytestmark = pytest.mark.django_db


@pytest.fixture
def editor(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("importer")
    grant(user, PERMS, faculty)
    return user


@pytest.fixture
def table(editor: User, faculty: OrganizationalUnit) -> MasterTableSnapshot:
    definition = _format(faculty, editor)
    return services.create_snapshot(
        data={"definition": definition, "period": "2026-1", "unit": faculty}, actor=editor
    )


def _xlsx(rows: list[list[Any]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


# --- Reading files -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.csv", "Documento,Dedicación,Horas\n1,TC,40\n2,MT,20\n"),
        ("a.csv", "Documento;Dedicación;Horas\r\n1;TC;40\r\n\r\n2;MT;20\r\n"),
        ("a.txt", "Documento\tDedicación\tHoras\n1\tTC\t40\n2\tMT\t20\n"),
        ("a.txt", "Documento|Dedicación|Horas\n1|TC|40\n2|MT|20\n"),
    ],
)
def test_delimited_text_is_read_with_its_delimiter(name: str, content: str) -> None:
    source = imports.read_file(name, content.encode())
    assert source.headers == ["Documento", "Dedicación", "Horas"]
    assert source.rows == [
        {"Documento": "1", "Dedicación": "TC", "Horas": "40"},
        {"Documento": "2", "Dedicación": "MT", "Horas": "20"},
    ]


def test_windows_1252_csv_is_accepted() -> None:
    source = imports.read_file("a.csv", "Documento,Dedicación\n1,TC\n".encode("cp1252"))
    assert source.headers == ["Documento", "Dedicación"]


def test_json_list_or_rows_object() -> None:
    records = [{"doc": "1", "horas": 40, "activo": True}, {"doc": "2", "nota": None}]
    for payload in (records, {"rows": records}):
        source = imports.read_file("a.json", json.dumps(payload).encode())
        assert source.headers == ["doc", "horas", "activo", "nota"]
        assert source.rows[0] == {"doc": "1", "horas": "40", "activo": "true", "nota": ""}
        assert source.rows[1]["nota"] == ""


@pytest.mark.parametrize("payload", ['{"a": 1}', "[1, 2]", '[{"a": {"nested": 1}}]', "not json"])
def test_json_must_be_flat_records(payload: str) -> None:
    with pytest.raises(ValidationError):
        imports.read_file("a.json", payload.encode())


def test_xlsx_values_come_without_spreadsheet_artefacts() -> None:
    content = _xlsx(
        [
            [None, None],
            ["Documento", "Horas", "Inicio", "Nota", "Documento"],
            [1001.0, 40.0, datetime.datetime(2026, 2, 1), 3.75, "x"],
        ]
    )
    source = imports.read_file("a.xlsx", content)
    assert source.headers == ["Documento", "Horas", "Inicio", "Nota", "Documento (2)"]
    assert source.rows == [
        {
            "Documento": "1001",
            "Horas": "40",
            "Inicio": "2026-02-01",
            "Nota": "3.75",
            "Documento (2)": "x",
        }
    ]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.pdf", b"%PDF"),
        ("noextension", b"a,b"),
        ("a.xlsx", b"not a zip"),
        ("a.csv", b""),
        ("a.csv", b"\xff\xfe\x00\x81\x8d"),
    ],
)
def test_unusable_files_are_refused(name: str, content: bytes) -> None:
    with pytest.raises(ValidationError):
        imports.read_file(name, content)


def test_size_and_row_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        imports.read_file("a.csv", b"a\n" + b"1\n" * (imports.MAX_IMPORT_BYTES // 2 + 1))
    monkeypatch.setattr(imports, "MAX_IMPORT_ROWS", 2)
    with pytest.raises(ValidationError):
        imports.read_file("a.csv", b"a\n1\n2\n3\n")
    with pytest.raises(ValidationError):
        imports.read_file("a.xlsx", _xlsx([["a"], [1], [2], [3]]))


def test_mapping_is_suggested_by_code_or_label_ignoring_case_and_accents(
    editor: User, faculty: OrganizationalUnit
) -> None:
    columns = list(_format(faculty, editor).columns.all())
    suggested = imports.suggest_mapping(columns, ["DOC", "dedicacion", "Total horas"])
    assert suggested == {"doc": "DOC", "dedicacion": "dedicacion", "horas": None}


# --- Services ------------------------------------------------------------------------------


def test_preview_writes_nothing_and_reports_problems(
    editor: User, table: MasterTableSnapshot
) -> None:
    content = b"Documento,Dedicacion,Horas,Extra\n1,TC,40,x\n2,XX,-3,y\n1,MT,10,z\n"
    preview = services.preview_import(
        snapshot_id=table.pk, filename="a.csv", content=content, actor=editor
    )
    assert preview["mapping"] == {"doc": "Documento", "dedicacion": "Dedicacion", "horas": "Horas"}
    assert preview["unmapped_headers"] == ["Extra"]
    assert preview["total_rows"] == 3
    assert preview["sample"][0] == {"doc": "1", "dedicacion": "TC", "horas": 40}
    assert [p["row"] for p in preview["problems"]] == [2, 3]
    assert set(preview["problems"][0]["messages"]) == {"dedicacion", "horas"}
    assert "_key" in preview["problems"][1]["messages"]
    assert table.rows.count() == 0


def test_apply_replaces_or_appends(editor: User, table: MasterTableSnapshot) -> None:
    first = b"Documento,Dedicacion,Horas\n1,TC,40\n2,MT,20\n"
    report = services.apply_import(
        snapshot_id=table.pk, filename="a.csv", content=first, actor=editor
    )
    assert report["rows"] == 2 and report["problems"] == []

    more = json.dumps([{"id": "3", "tipo": "HC", "h": 8}]).encode()
    mapping = {"doc": "id", "dedicacion": "tipo", "horas": "h"}
    report = services.apply_import(
        snapshot_id=table.pk,
        filename="b.json",
        content=more,
        mapping=mapping,
        mode="append",
        actor=editor,
    )
    assert report["rows"] == 3
    assert [r.values["doc"] for r in table.rows.all()] == ["1", "2", "3"]

    services.apply_import(
        snapshot_id=table.pk, filename="b.json", content=more, mapping=mapping, actor=editor
    )
    assert [r.values for r in table.rows.all()] == [{"doc": "3", "dedicacion": "HC", "horas": 8}]


def test_rows_with_problems_are_kept_as_entered_and_block_submission(
    editor: User, table: MasterTableSnapshot
) -> None:
    services.apply_import(
        snapshot_id=table.pk,
        filename="a.csv",
        content=b"Documento,Dedicacion,Horas\n1,TC,muchas\n",
        actor=editor,
    )
    assert table.rows.get().values["horas"] == "muchas"
    with pytest.raises(ValidationError):
        services.submit(snapshot_id=table.pk, actor=editor)


def test_bad_mappings_are_refused(editor: User, table: MasterTableSnapshot) -> None:
    content = b"Documento,Dedicacion,Horas\n1,TC,40\n"
    for mapping in ({"nope": "Documento"}, {"doc": "Missing"}, {"doc": None}):
        with pytest.raises(ValidationError):
            services.apply_import(
                snapshot_id=table.pk,
                filename="a.csv",
                content=content,
                mapping=mapping,
                actor=editor,
            )


def test_only_drafts_in_scope_can_be_imported(
    editor: User,
    table: MasterTableSnapshot,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    other_faculty: OrganizationalUnit,
) -> None:
    content = b"Documento,Dedicacion,Horas\n1,TC,40\n"
    outsider = make_user("outsider")
    grant(outsider, PERMS, other_faculty)
    with pytest.raises(PermissionDenied):
        services.preview_import(
            snapshot_id=table.pk, filename="a.csv", content=content, actor=outsider
        )
    services.apply_import(snapshot_id=table.pk, filename="a.csv", content=content, actor=editor)
    services.submit(snapshot_id=table.pk, actor=editor)
    with pytest.raises(ValidationError):
        services.apply_import(snapshot_id=table.pk, filename="a.csv", content=content, actor=editor)


# --- API -----------------------------------------------------------------------------------


def _upload(name: str, content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content)


def test_api_preview_then_import_with_a_mapping(
    editor: User, table: MasterTableSnapshot, client_for: Callable[..., APIClient]
) -> None:
    client = client_for(editor)
    base = f"/api/v1/master-tables/tables/{table.pk}/import"
    content = _xlsx([["ID", "Tipo", "Horas semanales"], ["7", "TC", 40]])

    preview = client.post(
        f"{base}/preview/", {"file": _upload("a.xlsx", content)}, format="multipart"
    )
    assert preview.status_code == 200, preview.content
    assert preview.json()["mapping"] == {"doc": None, "dedicacion": None, "horas": None}

    mapping = json.dumps({"doc": "ID", "dedicacion": "Tipo", "horas": "Horas semanales"})
    done = client.post(
        f"{base}/",
        {"file": _upload("a.xlsx", content), "mapping": mapping, "mode": "replace"},
        format="multipart",
    )
    assert done.status_code == 200, done.content
    assert done.json() == {"rows": 1, "completeness": 100.0, "problems": []}
    assert table.rows.get().values == {"doc": "7", "dedicacion": "TC", "horas": 40}


def test_api_reports_unreadable_files_as_validation_errors(
    editor: User, table: MasterTableSnapshot, client_for: Callable[..., APIClient]
) -> None:
    response = client_for(editor).post(
        f"/api/v1/master-tables/tables/{table.pk}/import/preview/",
        {"file": _upload("a.exe", b"MZ")},
        format="multipart",
    )
    assert response.status_code == 400


def test_api_import_needs_fill_permission(
    table: MasterTableSnapshot,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    client_for: Callable[..., APIClient],
) -> None:
    reader = make_user("reader")
    grant(reader, ["master_tables.view_mastertablesnapshot"], faculty)
    response = client_for(reader).post(
        f"/api/v1/master-tables/tables/{table.pk}/import/",
        {"file": _upload("a.csv", b"Documento\n1\n")},
        format="multipart",
    )
    assert response.status_code == 403
    assert table.rows.count() == 0


def test_definition_columns_are_unchanged_by_imports(
    editor: User, table: MasterTableSnapshot
) -> None:
    services.apply_import(
        snapshot_id=table.pk,
        filename="a.csv",
        content=b"Documento,Nueva\n1,x\n",
        actor=editor,
    )
    definition = MasterTableDefinition.objects.get(pk=table.definition_id)
    assert [c.code for c in MasterTableColumn.objects.filter(definition=definition)] == [
        "doc",
        "dedicacion",
        "horas",
    ]
