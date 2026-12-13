"""Process reports (PDF/XLSX/CSV) and historical comparison."""

import io
from decimal import Decimal
from typing import Any

import pytest
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.quality_processes import judgment_services as js
from apps.quality_processes import reports
from apps.quality_processes.models import QualityProcess, Requirement
from apps.quality_processes.tests.test_judgments import _deliberate, setup  # noqa: F401

pytestmark = pytest.mark.django_db


def _approve(s: dict[str, Any]) -> None:
    coord, req = s["coord"], s["reqs"][0]
    d = _deliberate(s)
    j = js.save_judgment(
        requirement_id=req.pk,
        data={"value": Decimal("5"), "justification": "Evidencia suficiente", "deliberation": d},
        actor=coord,
    )
    js.submit_judgment(judgment_id=j.pk, actor=coord)
    js.approve_judgment(judgment_id=j.pk, actor=coord)


def test_report_includes_approved_judgments_in_every_format(
    setup: dict[str, Any],  # noqa: F811
    client_for: Any,
) -> None:
    _approve(setup)
    data = reports.report_data(setup["process"])
    by_code = {r["code"]: r for r in data["requirements"]}
    assert by_code["F1"]["judgment"]["value"] == "5.00"
    assert by_code["F2"]["judgment"] is None
    client: APIClient = client_for(setup["coord"])
    pid = setup["process"].pk
    pdf = client.get(f"/api/v1/quality/processes/{pid}/report/")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    xlsx = client.get(f"/api/v1/quality/processes/{pid}/report/?as=xlsx")
    sheet = load_workbook(io.BytesIO(xlsx.content)).worksheets[0]
    assert sheet.cell(row=2, column=1).value == "F1"
    csv = client.get(f"/api/v1/quality/processes/{pid}/report/?as=csv")
    assert b"Evidencia suficiente" in csv.content
    assert client.get(f"/api/v1/quality/processes/{pid}/report/?as=doc").status_code == 400
    assert client_for(None).get(f"/api/v1/quality/processes/{pid}/report/").status_code in (
        401,
        403,
    )


def test_comparison_flags_framework_changes(setup: dict[str, Any], client_for: Any) -> None:  # noqa: F811
    _approve(setup)
    old = setup["process"]
    new = QualityProcess.objects.create(
        kind=old.kind,
        subject_kind=old.subject_kind,
        responsible_unit=old.responsible_unit,
        name="Autoevaluación 2030",
        evaluation_model=old.evaluation_model,
        framework_version=old.framework_version,
        status="planning",
        created_by=setup["coord"],
    )
    node = setup["reqs"][0].framework_node
    Requirement.objects.create(process=new, framework_node=node, code="F1", name="Factor 1")
    out = reports.compare(new, old)
    assert out["comparable"] is True
    assert out["requirements"][0]["previous_value"] == "5.00"
    assert out["requirements"][0]["current_value"] is None and out["only_in_previous"] == ["F2"]
    res = client_for(setup["coord"]).get(
        f"/api/v1/quality/processes/{new.pk}/compare/?other={old.pk}"
    )
    assert res.status_code == 200 and res.json()["previous"]["id"] == old.pk
