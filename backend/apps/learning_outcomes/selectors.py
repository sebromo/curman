from collections import defaultdict
from typing import Any

from .models import Kind, LearningOutcome, OutcomeMapping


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
