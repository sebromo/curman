from collections import defaultdict
from decimal import Decimal
from typing import Any

from .models import (
    LearningContent,
    LearningOutcome,
    LearningUnit,
    OutcomeAlignment,
    OutcomeAssessment,
    OutcomeMapping,
    PerformanceIndicator,
    Scope,
)


def coverage(version_id: int) -> dict[str, Any]:
    """Coverage and gap analysis of one curriculum version, down to units and indicators."""
    from apps.curriculum.models import Course

    outcomes = list(
        LearningOutcome.objects.filter(curriculum_version_id=version_id, is_active=True)
    )
    program = [o for o in outcomes if o.scope == Scope.PROGRAM]
    course = [o for o in outcomes if o.scope == Scope.COURSE]
    mappings = list(
        OutcomeMapping.objects.filter(
            course_outcome__curriculum_version_id=version_id
        ).select_related("level", "course_outcome", "program_outcome")
    )
    matrix: dict[str, dict[str, str]] = defaultdict(dict)
    for m in mappings:
        matrix[m.program_outcome.code][m.course_outcome.code] = m.level.code
    mapped_program = {m.program_outcome_id for m in mappings}
    mapped_course = {m.course_outcome_id for m in mappings}
    courses = Course.objects.filter(version_id=version_id)
    courses_with_outcomes = {o.course_id for o in course}
    support = {o.code: sum(1 for m in mappings if m.program_outcome_id == o.pk) for o in program}

    units = list(
        LearningUnit.objects.filter(course__version_id=version_id)
        .select_related("course")
        .prefetch_related("outcomes")
    )
    indicators = list(
        PerformanceIndicator.objects.filter(unit__course__version_id=version_id)
        .select_related("unit__course")
        .prefetch_related("contents", "criteria")
    )
    contents = LearningContent.objects.filter(course__version_id=version_id).count()
    units_with_indicators = {i.unit_id for i in indicators}
    developed = {o.pk for u in units for o in u.outcomes.all()}

    def unit_label(u: LearningUnit) -> str:
        return f"{u.course.code} · {u.code}"

    def indicator_label(i: PerformanceIndicator) -> str:
        return f"{i.unit.course.code} · {i.code}"

    return {
        "matrix": matrix,
        "unmapped_program_outcomes": sorted(o.code for o in program if o.pk not in mapped_program),
        "unmapped_course_outcomes": sorted(o.code for o in course if o.pk not in mapped_course),
        "courses_without_outcomes": sorted(
            c.code for c in courses if c.pk not in courses_with_outcomes
        ),
        "program_outcome_support": support,
        "single_support_program_outcomes": sorted(code for code, n in support.items() if n == 1),
        "course_outcomes_without_units": sorted(o.code for o in course if o.pk not in developed),
        "units_without_indicators": sorted(
            unit_label(u) for u in units if u.pk not in units_with_indicators
        ),
        "indicators_without_content": sorted(
            indicator_label(i) for i in indicators if not i.contents.all()
        ),
        "indicators_without_criteria": sorted(
            indicator_label(i) for i in indicators if not i.criteria.all()
        ),
        "totals": {
            "program_outcomes": len(program),
            "course_outcomes": len(course),
            "mappings": len(mappings),
            "units": len(units),
            "indicators": len(indicators),
            "contents": contents,
        },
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

    `indicative_from_courses` aggregates the latest results of the course outcomes supporting a
    program outcome, weighted by the contribution level's value. It is a configurable,
    *indicative* figure that never replaces a direct assessment of the program outcome; both are
    shown separately.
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
            "scope": o.scope,
            "course": o.course.code if o.course else None,
            "target": None if o.target is None else str(o.target),
            "history": [_assessment_row(a) for a in history],
            "latest": None if latest is None else _assessment_row(latest),
            "met": met,
            "indicative_from_courses": None,
        }
    mappings = OutcomeMapping.objects.filter(
        course_outcome__curriculum_version_id=version_id
    ).select_related("level")
    weighted: dict[int, tuple[Decimal, Decimal]] = {}
    for m in mappings:
        if m.course_outcome_id in latest_result and m.program_outcome_id in rows:
            total, weight = weighted.get(m.program_outcome_id, (Decimal(0), Decimal(0)))
            w = Decimal(m.level.value)
            weighted[m.program_outcome_id] = (
                total + latest_result[m.course_outcome_id] * w,
                weight + w,
            )
    for program_id, (total, weight) in weighted.items():
        if weight:
            rows[program_id]["indicative_from_courses"] = str(round(total / weight, 2))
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
    """Chain per program outcome: regulatory alignment → program outcome → supporting course
    outcomes and courses → the learning units that develop them → their performance indicators →
    the learning content behind each indicator; with latest assessments and linked evidence.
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
        course_outcome__curriculum_version_id=version_id,
        course_outcome_id__in=outcomes,
        program_outcome_id__in=outcomes,
    ).select_related("level"):
        support[m.program_outcome_id].append(m)
    latest: dict[int, OutcomeAssessment] = {}
    for a in OutcomeAssessment.objects.filter(outcome_id__in=outcomes).order_by(
        "outcome_id", "assessed_at", "pk"
    ):
        latest[a.outcome_id] = a
    units_of: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for unit in (
        LearningUnit.objects.filter(course__version_id=version_id)
        .prefetch_related("outcomes", "indicators__contents")
        .order_by("position", "code")
    ):
        entry = {
            "code": unit.code,
            "name": unit.name,
            "indicators": [
                {
                    "code": i.code,
                    "statement": i.statement,
                    "contents": [c.title for c in i.contents.all()],
                }
                for i in unit.indicators.all()
            ],
        }
        for o in unit.outcomes.all():
            units_of[o.pk].append(entry)

    def evidence_count(o: LearningOutcome) -> int:
        return int(links_for_target(o).count())

    chain = []
    for program in (o for o in outcomes.values() if o.scope == Scope.PROGRAM):
        supporting = []
        for m in sorted(
            support.get(program.pk, []), key=lambda m: outcomes[m.course_outcome_id].code
        ):
            co = outcomes.get(m.course_outcome_id)
            if co is None:
                continue
            supporting.append(
                {
                    "code": co.code,
                    "course": co.course.code if co.course else None,
                    "course_name": co.course.name if co.course else None,
                    "level": m.level.name,
                    "alignments": alignments.get(co.pk, []),
                    "latest": _assessment_row(latest[co.pk]) if co.pk in latest else None,
                    "evidence": evidence_count(co),
                    "units": units_of.get(co.pk, []),
                }
            )
        chain.append(
            {
                "code": program.code,
                "description": program.description,
                "alignments": alignments.get(program.pk, []),
                "latest": _assessment_row(latest[program.pk]) if program.pk in latest else None,
                "evidence": evidence_count(program),
                "supporting": supporting,
            }
        )
    return sorted(chain, key=lambda r: r["code"])
