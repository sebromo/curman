from collections import defaultdict
from decimal import Decimal
from typing import Any

from .models import Kind, LearningOutcome, OutcomeAlignment, OutcomeAssessment, OutcomeMapping


def coverage(version_id: int) -> dict[str, Any]:
    """Coverage and gap analysis of one curriculum version."""
    from apps.curriculum.models import Course

    outcomes = list(
        LearningOutcome.objects.filter(curriculum_version_id=version_id, is_active=True)
    )
    raps = [o for o in outcomes if o.kind == Kind.RAP]
    raas = [o for o in outcomes if o.kind == Kind.RAA]
    mappings = list(
        OutcomeMapping.objects.filter(raa__curriculum_version_id=version_id).select_related("level")
    )
    matrix: dict[str, dict[str, str]] = defaultdict(dict)
    for m in mappings:
        matrix[m.rap.code][m.raa.code] = m.level.code
    mapped_raps = {m.rap_id for m in mappings}
    mapped_raas = {m.raa_id for m in mappings}
    courses = Course.objects.filter(version_id=version_id)
    courses_with_raa = {o.course_id for o in raas}
    rap_support = {o.code: sum(1 for m in mappings if m.rap_id == o.pk) for o in raps}
    return {
        "matrix": matrix,
        "unmapped_raps": sorted(o.code for o in raps if o.pk not in mapped_raps),
        "unmapped_raas": sorted(o.code for o in raas if o.pk not in mapped_raas),
        "courses_without_raa": sorted(c.code for c in courses if c.pk not in courses_with_raa),
        "rap_support": rap_support,
        "single_support_raps": sorted(code for code, n in rap_support.items() if n == 1),
        "totals": {"raps": len(raps), "raas": len(raas), "mappings": len(mappings)},
    }


def _assessment_row(a: OutcomeAssessment) -> dict[str, Any]:
    rate = None
    if a.students_assessed and a.students_achieved is not None:
        rate = round(a.students_achieved * 100 / a.students_assessed, 1)
    return {
        "period": a.period,
        "method": a.method,
        "result": None if a.result is None else str(a.result),
        "students_assessed": a.students_assessed,
        "students_achieved": a.students_achieved,
        "achievement_rate": rate,
    }


def achievement(version_id: int) -> dict[str, Any]:
    """Recorded achievement per outcome and period, compared with each outcome's target.

    `indicative_from_raa` aggregates the latest results of the RAA supporting a RAP, weighted by
    the contribution level's value. It is a configurable, *indicative* figure that never replaces
    a direct RAP assessment; both are shown separately.
    """
    outcomes = list(
        LearningOutcome.objects.filter(curriculum_version_id=version_id, is_active=True)
        .select_related("course")
        .prefetch_related("assessments")
    )
    rows: dict[int, dict[str, Any]] = {}
    latest_result: dict[int, Decimal] = {}
    for o in outcomes:
        history = sorted(o.assessments.all(), key=lambda a: (a.assessed_at, a.pk))
        latest = history[-1] if history else None
        if latest is not None and latest.result is not None:
            latest_result[o.pk] = latest.result
        met = None
        if latest is not None and latest.result is not None and o.target is not None:
            met = latest.result >= o.target
        rows[o.pk] = {
            "id": o.pk,
            "code": o.code,
            "kind": o.kind,
            "course": o.course.code if o.course else None,
            "target": None if o.target is None else str(o.target),
            "history": [_assessment_row(a) for a in history],
            "latest": None if latest is None else _assessment_row(latest),
            "met": met,
            "indicative_from_raa": None,
        }
    mappings = OutcomeMapping.objects.filter(raa__curriculum_version_id=version_id).select_related(
        "level"
    )
    weighted: dict[int, tuple[Decimal, Decimal]] = {}
    for m in mappings:
        if m.raa_id in latest_result and m.rap_id in rows:
            total, weight = weighted.get(m.rap_id, (Decimal(0), Decimal(0)))
            w = Decimal(m.level.value)
            weighted[m.rap_id] = (total + latest_result[m.raa_id] * w, weight + w)
    for rap_id, (total, weight) in weighted.items():
        if weight:
            rows[rap_id]["indicative_from_raa"] = str(round(total / weight, 2))
    values = list(rows.values())
    return {
        "outcomes": values,
        "summary": {
            "assessed": sum(1 for r in values if r["latest"] is not None),
            "not_assessed": sorted(r["code"] for r in values if r["latest"] is None),
            "below_target": sorted(r["code"] for r in values if r["met"] is False),
            "without_target": sorted(r["code"] for r in values if r["target"] is None),
        },
    }


def traceability(version_id: int) -> list[dict[str, Any]]:
    """Chain per program outcome: regulatory alignment → RAP → supporting RAA and courses →
    latest assessments → linked evidence.
    """
    from apps.evidence.services import links_for_target

    outcomes = {
        o.pk: o
        for o in LearningOutcome.objects.filter(
            curriculum_version_id=version_id, is_active=True
        ).select_related("course")
    }
    alignments: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for alignment in OutcomeAlignment.objects.filter(outcome_id__in=outcomes).select_related(
        "framework_node__version__framework"
    ):
        node = alignment.framework_node
        alignments[alignment.outcome_id].append(
            {
                "node": node.code,
                "name": node.name,
                "framework": f"{node.version.framework.code} {node.version.label}",
                "verification_status": node.verification_status,
            }
        )
    support: dict[int, list[OutcomeMapping]] = defaultdict(list)
    for m in OutcomeMapping.objects.filter(
        raa__curriculum_version_id=version_id,
        raa_id__in=outcomes,
        rap_id__in=outcomes,
    ).select_related("level"):
        support[m.rap_id].append(m)
    latest: dict[int, OutcomeAssessment] = {}
    for a in OutcomeAssessment.objects.filter(outcome_id__in=outcomes).order_by(
        "outcome_id", "assessed_at", "pk"
    ):
        latest[a.outcome_id] = a

    def evidence_count(o: LearningOutcome) -> int:
        return int(links_for_target(o).count())

    chain = []
    for rap in (o for o in outcomes.values() if o.kind == Kind.RAP):
        raas = []
        for m in sorted(support.get(rap.pk, []), key=lambda m: outcomes[m.raa_id].code):
            raa = outcomes.get(m.raa_id)
            if raa is None:
                continue
            raas.append(
                {
                    "code": raa.code,
                    "course": raa.course.code if raa.course else None,
                    "course_name": raa.course.name if raa.course else None,
                    "level": m.level.name,
                    "alignments": alignments.get(raa.pk, []),
                    "latest": _assessment_row(latest[raa.pk]) if raa.pk in latest else None,
                    "evidence": evidence_count(raa),
                }
            )
        chain.append(
            {
                "code": rap.code,
                "description": rap.description,
                "alignments": alignments.get(rap.pk, []),
                "latest": _assessment_row(latest[rap.pk]) if rap.pk in latest else None,
                "evidence": evidence_count(rap),
                "supporting": raas,
            }
        )
    return sorted(chain, key=lambda r: r["code"])
