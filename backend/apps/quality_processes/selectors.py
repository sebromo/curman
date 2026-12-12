"""Read models for quality processes: readiness and the submission dossier."""

from typing import Any

from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q

from apps.evidence.models import EvidenceLink

from . import services
from .models import QualityProcess, Requirement, RequirementStatus


def _evidence_by_requirement(process: QualityProcess) -> dict[int, dict[str, int]]:
    ct = ContentType.objects.get_for_model(Requirement)
    rows = (
        EvidenceLink.objects.filter(target_type=ct, target_id__in=process.requirements.values("pk"))
        .values("target_id")
        .annotate(
            total=Count("id"),
            verified=Count("id", filter=Q(version__verification_status="verified")),
        )
    )
    return {int(r["target_id"]): {"total": r["total"], "verified": r["verified"]} for r in rows}


def readiness(process: QualityProcess) -> dict[str, Any]:
    requirements = list(process.requirements.all())
    evidence = _evidence_by_requirement(process)
    counts = dict.fromkeys(RequirementStatus.values, 0)
    for r in requirements:
        counts[r.status] += 1
    applicable = [r for r in requirements if r.status != RequirementStatus.NOT_APPLICABLE]
    ready = counts[RequirementStatus.READY]
    without_evidence = [r.code for r in applicable if evidence.get(r.pk, {}).get("total", 0) == 0]
    unverified = [
        r.code
        for r in applicable
        if evidence.get(r.pk, {}).get("total", 0) > evidence.get(r.pk, {}).get("verified", 0)
    ]
    next_steps = {
        to: services.transition_blockers(process, to)
        for to in services.allowed_transitions(process)
    }
    return {
        "requirement_count": len(requirements),
        "by_status": counts,
        "ready_percent": round(100 * ready / len(applicable), 1) if applicable else None,
        "without_evidence": without_evidence,
        "with_unverified_evidence": unverified,
        "findings": {
            kind: process.findings.filter(kind=kind).count()
            for kind in ("strength", "weakness", "recommendation", "observation")
        },
        "pin_provisional": process.pin_provisional,
        "transitions": [{"to": to, "blockers": blockers} for to, blockers in next_steps.items()],
    }


def dossier(process: QualityProcess) -> dict[str, Any]:
    """Everything a submission package needs, as data (exports render it). It never claims that
    anything was filed with an external system."""
    evidence = _evidence_by_requirement(process)
    ct = ContentType.objects.get_for_model(Requirement)
    links = (
        EvidenceLink.objects.filter(target_type=ct, target_id__in=process.requirements.values("pk"))
        .select_related("version__item")
        .order_by("target_id", "version__item__name")
    )
    by_requirement: dict[int, list[dict[str, Any]]] = {}
    for link in links:
        by_requirement.setdefault(int(link.target_id), []).append(
            {
                "item": link.version.item.name,
                "version": link.version.number,
                "verification": link.version.verification_status,
                "purpose": link.purpose,
            }
        )
    return {
        "process": {
            "id": process.pk,
            "name": process.name,
            "kind": process.kind,
            "status": process.status,
            "subject": str(process.program) if process.program_id else process.subject_kind,
            "unit": str(process.responsible_unit),
            "framework_version": str(process.framework_version)
            if process.framework_version_id
            else None,
            "pin_provisional": process.pin_provisional,
            "pin_reason": process.pin_reason,
            "reference_date": process.reference_date.isoformat()
            if process.reference_date
            else None,
            "submitted_on": process.submitted_on.isoformat() if process.submitted_on else None,
            "external_reference": process.external_reference,
        },
        "requirements": [
            {
                "code": r.code,
                "name": r.name,
                "depth": r.depth,
                "status": r.status,
                "notes": r.notes,
                "not_applicable_reason": r.not_applicable_reason,
                "evidence_count": evidence.get(r.pk, {}).get("total", 0),
                "evidence": by_requirement.get(r.pk, []),
            }
            for r in process.requirements.order_by("position")
        ],
        "findings": [
            {
                "kind": f.kind,
                "source": f.source,
                "requirement": f.requirement.code if f.requirement_id and f.requirement else None,
                "description": f.description,
                "improvement_plan": f.improvement_plan_id,
            }
            for f in process.findings.select_related("requirement")
        ],
        "participants": [
            {"person": str(p.person), "role": p.role}
            for p in process.participants.select_related("person")
        ],
    }
