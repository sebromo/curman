"""Process reports (PDF/XLSX/CSV) and historical comparison between processes.

Reports are generated from recorded data only: approved judgments, recorded findings and the
improvement plan's three dimensions, never recomputed or invented. Comparisons flag when the two
processes used different framework versions or evaluation scales, because then values are not
directly comparable."""

from typing import Any

from django.utils import timezone
from django.utils.translation import gettext as _

from apps.improvement_plans.effectiveness import dimensions_for
from common import exports

from . import selectors
from .models import AcademicJudgment, JudgmentStatus, QualityProcess


def _approved_judgments(process: QualityProcess) -> dict[int, AcademicJudgment]:
    rows = AcademicJudgment.objects.filter(
        requirement__process=process, status=JudgmentStatus.APPROVED
    ).select_related("deciding_committee")
    return {j.requirement_id: j for j in rows}


def report_data(process: QualityProcess) -> dict[str, Any]:
    base = selectors.dossier(process)
    judgments = _approved_judgments(process)
    by_code = {r.code: r.pk for r in process.requirements.all()}
    for row in base["requirements"]:
        j = judgments.get(by_code.get(row["code"], -1))
        row["judgment"] = (
            None
            if j is None
            else {
                "version": j.version,
                "value": None if j.value is None else str(j.value),
                "level": j.level_label,
                "justification": j.justification,
                "committee": str(j.deciding_committee) if j.deciding_committee_id else None,
                "decided_on": j.decided_on.isoformat() if j.decided_on else None,
            }
        )
    plans = {f["improvement_plan"] for f in base["findings"] if f["improvement_plan"]}
    base["improvement_plans"] = dimensions_for(plans)
    base["readiness"] = selectors.readiness(process)
    base["generated_at"] = timezone.now().isoformat(timespec="seconds")
    return base


def _tables(data: dict[str, Any]) -> list[exports.Table]:
    requirements = exports.Table(
        title=_("Requirements"),
        headers=[
            _("Code"),
            _("Name"),
            _("Status"),
            _("Evidence"),
            _("Judgment value"),
            _("Judgment level"),
            _("Justification"),
        ],
        rows=[
            [
                r["code"],
                r["name"],
                r["status"],
                r["evidence_count"],
                (r["judgment"] or {}).get("value"),
                (r["judgment"] or {}).get("level"),
                (r["judgment"] or {}).get("justification"),
            ]
            for r in data["requirements"]
        ],
    )
    findings = exports.Table(
        title=_("Findings"),
        headers=[_("Kind"), _("Requirement"), _("Description"), _("Source")],
        rows=[
            [f["kind"], f["requirement"], f["description"], f["source"]] for f in data["findings"]
        ],
    )
    plans = exports.Table(
        title=_("Improvement"),
        headers=[
            _("Plan"),
            _("Actions"),
            _("Verified %"),
            _("Deliverables accepted"),
            _("Objectives"),
            _("Objectives evaluated"),
        ],
        rows=[
            [
                p["name"],
                p["dimensions"]["execution"]["actions"],
                p["dimensions"]["execution"]["verified_percent"],
                p["dimensions"]["deliverables"]["accepted"],
                p["dimensions"]["effectiveness"]["objectives"],
                p["dimensions"]["effectiveness"]["evaluated"],
            ]
            for p in data["improvement_plans"]
        ],
    )
    return [requirements, findings, plans]


def render(process: QualityProcess, fmt: str) -> tuple[bytes, str, str]:
    data = report_data(process)
    tables = _tables(data)
    stem = f"curman-process-{process.pk}"
    if fmt == "xlsx":
        return exports.xlsx_bytes(tables), exports.XLSX, f"{stem}.xlsx"
    if fmt == "csv":
        return exports.csv_bytes(tables[0]), exports.CSV, f"{stem}.csv"
    info = data["process"]
    summary = [
        f"{_('Kind')}: {info['kind']} · {_('Status')}: {info['status']}",
        f"{_('Unit')}: {info['unit']} · {_('Subject')}: {info['subject']}",
        f"{_('Framework version')}: {info['framework_version'] or '-'}"
        + (f" ({_('provisional')})" if info["pin_provisional"] else ""),
        _("Generated from recorded data on %(when)s. It is not proof of any external filing.")
        % {"when": data["generated_at"]},
    ]
    sections = [exports.Section(heading=_("Summary"), paragraphs=summary)]
    sections += [exports.Section(heading=t.title, tables=[t]) for t in tables]
    return (
        exports.pdf_bytes(info["name"], _("Quality process report"), sections),
        exports.PDF,
        f"{stem}.pdf",
    )


def compare(current: QualityProcess, previous: QualityProcess) -> dict[str, Any]:
    """Requirement-by-requirement comparison matched on the requirement code."""
    warnings: list[str] = []
    if current.framework_version_id != previous.framework_version_id:
        warnings.append("framework_version_differs")
    cm, pm = current.evaluation_model, previous.evaluation_model
    if (cm is None) != (pm is None) or (
        cm is not None
        and pm is not None
        and (cm.pk != pm.pk and (cm.scale_min, cm.scale_max) != (pm.scale_min, pm.scale_max))
    ):
        warnings.append("evaluation_scale_differs")
    elif cm is not None and pm is not None and cm.pk != pm.pk:
        warnings.append("evaluation_model_differs")
    now_j, before_j = _approved_judgments(current), _approved_judgments(previous)
    before = {r.code: r for r in previous.requirements.all()}
    rows = []
    seen: set[str] = set()
    for r in current.requirements.order_by("position"):
        seen.add(r.code)
        old = before.get(r.code)
        a = now_j.get(r.pk)
        b = None if old is None else before_j.get(old.pk)
        delta = None
        if (
            a
            and b
            and a.value is not None
            and b.value is not None
            and "evaluation_scale_differs" not in warnings
        ):
            delta = str(a.value - b.value)
        rows.append(
            {
                "code": r.code,
                "name": r.name,
                "in_previous": old is not None,
                "name_changed": old is not None and old.name.strip() != r.name.strip(),
                "current_value": None if not a or a.value is None else str(a.value),
                "current_level": a.level_label if a else "",
                "previous_value": None if not b or b.value is None else str(b.value),
                "previous_level": b.level_label if b else "",
                "delta": delta,
            }
        )
    removed = [code for code in before if code not in seen]
    return {
        "current": {"id": current.pk, "name": current.name},
        "previous": {"id": previous.pk, "name": previous.name},
        "warnings": warnings,
        "comparable": not warnings,
        "requirements": rows,
        "only_in_previous": removed,
    }
