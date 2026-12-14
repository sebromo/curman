"""The archive package of an archived quality process.

When a process is archived its record becomes read-only (the models refuse changes). The archive
package is what the institution's records-management system receives: a ZIP with the dossier,
the decisions and the evidence files, and a manifest with a SHA-256 for each file."""

import hashlib
import io
import json
import zipfile
from typing import Any

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.evidence import services as evidence_services
from apps.evidence.models import EvidenceLink
from apps.identity.models import User
from common.uploads import private_storage, safe_filename

from . import reports, retention, selectors
from .judgment_serializers import (
    AcademicJudgmentSerializer,
    DeliberationSerializer,
    ProcessSnapshotSerializer,
)
from .models import (
    AcademicJudgment,
    Finding,
    IndividualAssessment,
    ProcessActivity,
    ProcessStatus,
    QualityProcess,
    Requirement,
)
from .serializers import ExternalDecisionSerializer, StatusChangeSerializer

FORMAT_VERSION = 1


# --- Archive package ----------------------------------------------------------------------------


def _targets(process: QualityProcess) -> list[tuple[ContentType, Any]]:
    """Every record of the process that evidence can be linked to, as (type, ids)."""
    ct = ContentType.objects.get_for_model
    return [
        (ct(QualityProcess), [process.pk]),
        (ct(Requirement), process.requirements.values("pk")),
        (ct(Finding), process.findings.values("pk")),
        (ct(AcademicJudgment), process.judgments.values("pk")),
        (ct(IndividualAssessment), process.individual_assessments.values("pk")),
        (ct(ProcessActivity), process.activities.values("pk")),
    ]


def _evidence_links(process: QualityProcess) -> list[EvidenceLink]:
    links: list[EvidenceLink] = []
    for content_type, ids in _targets(process):
        links += list(
            EvidenceLink.objects.filter(target_type=content_type, target_id__in=ids)
            .select_related("version__item__responsible_unit", "target_type")
            .order_by("version__item__name", "version__number", "pk")
        )
    return links


def _json(data: Any) -> bytes:
    return json.dumps(data, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2).encode()


def package(process: QualityProcess, actor: User) -> tuple[bytes, str]:
    """The archive package of an archived process, as (zip bytes, file name). Evidence files the
    actor may not open (e.g. confidential) are listed in the manifest as withheld, never added.
    Individual assessments stay out: they are personal working records, and the approved
    judgments are the institution's formal result."""
    if process.status != ProcessStatus.ARCHIVED:
        raise ValidationError(_("Only an archived process has an archive package."))
    files: dict[str, bytes] = {}
    pdf, _type, _name = reports.render(process, "pdf")
    files["dossier/dossier.pdf"] = pdf
    xlsx, _type, _name = reports.render(process, "xlsx")
    files["dossier/dossier.xlsx"] = xlsx
    files["dossier/dossier.json"] = _json(selectors.dossier(process))
    files["record/history.json"] = _json(
        StatusChangeSerializer(process.history.select_related("actor"), many=True).data
    )
    files["record/snapshots.json"] = _json(
        ProcessSnapshotSerializer(process.snapshots.all(), many=True).data
    )
    decision = getattr(process, "decision", None)
    files["decisions/external_decision.json"] = _json(
        ExternalDecisionSerializer(decision).data if decision is not None else None
    )
    files["decisions/judgments.json"] = _json(
        AcademicJudgmentSerializer(
            process.judgments.select_related("requirement", "deciding_committee", "approved_by"),
            many=True,
        ).data
    )
    files["decisions/deliberations.json"] = _json(
        DeliberationSerializer(
            process.deliberations.select_related("requirement", "committee").prefetch_related(
                "entries__author"
            ),
            many=True,
        ).data
    )

    evidence: list[dict[str, Any]] = []
    withheld: list[dict[str, Any]] = []
    seen: set[int] = set()
    storage = private_storage()
    for link in _evidence_links(process):
        version = link.version
        entry = {
            "item": version.item.name,
            "version": version.number,
            "linked_to": f"{link.target_type.model}:{link.target_id}",
            "purpose": link.purpose,
            "verification": version.verification_status,
            "sha256": version.sha256,
        }
        if not evidence_services.can_access_version(actor, version):
            withheld.append({**entry, "reason": "no access"})
            continue
        name = safe_filename(version.original_filename)
        path = f"evidence/{version.item_id}-v{version.number}-{name}"
        entry["file"] = path
        evidence.append(entry)
        if version.pk in seen:
            continue
        seen.add(version.pk)
        with storage.open(version.storage_path, "rb") as handle:
            files[path] = handle.read()

    info = retention.retention(process)
    manifest = {
        "format_version": FORMAT_VERSION,
        "generated_at": timezone.now(),
        "generated_by": actor.username,
        "process": {
            "id": process.pk,
            "name": process.name,
            "kind": process.kind,
            "unit": str(process.responsible_unit),
            "archived_at": info["archived_at"],
        },
        "retention": {
            "years": info["retention_years"],
            "until": info["retention_until"],
            "basis": info["basis"],
            "disposition": info["disposition"],
        },
        "evidence": evidence,
        "withheld": withheld,
        "files": [
            {"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for path, data in sorted(files.items())
        ],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", _json(manifest))
        for path, data in sorted(files.items()):
            archive.writestr(path, data)
    stamp = timezone.localdate().isoformat()
    return buffer.getvalue(), f"curman-archive-{process.pk}-{stamp}.zip"
