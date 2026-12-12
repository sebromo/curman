"""Write use cases of the learning-outcomes module."""

from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.curriculum.models import CurriculumVersion, VersionStatus
from apps.identity.models import User

from .models import LearningOutcome, OutcomeAlignment, OutcomeAssessment, OutcomeMapping


@transaction.atomic
def record_assessment(
    *,
    outcome: LearningOutcome,
    period: str,
    method: str,
    result: Decimal | None,
    students_assessed: int | None,
    students_achieved: int | None,
    observations: str,
    actor: User,
) -> OutcomeAssessment:
    """Records achievement evidence. Nothing is inferred: the result is what the program reports."""
    require(
        actor,
        "learning_outcomes.add_outcomeassessment",
        outcome.curriculum_version.program.unit,
    )
    if not outcome.is_active:
        raise ValidationError(_("Inactive outcomes cannot be assessed."))
    if students_achieved is not None and (
        students_assessed is None or students_achieved > students_assessed
    ):
        raise ValidationError(_("Students who achieved cannot exceed students assessed."))
    if result is None and students_assessed is None:
        raise ValidationError(_("Record a result or the number of students assessed."))
    assessment = OutcomeAssessment.objects.create(
        outcome=outcome,
        period=period,
        method=method,
        result=result,
        students_assessed=students_assessed,
        students_achieved=students_achieved,
        observations=observations,
        assessed_by=actor,
    )
    audit.record(
        actor=actor, action="create", entity=assessment, changes=audit.snapshot(assessment)
    )
    return assessment


@transaction.atomic
def copy_outcomes(*, source_id: int, target_id: int, actor: User) -> dict[str, Any]:
    """Copies outcomes, RAA→RAP mappings and regulatory alignments from a version into a draft
    of the same program (typically one created with "new draft"). Courses are matched by code;
    course outcomes whose course no longer exists are reported, not invented.
    """
    source = CurriculumVersion.objects.select_related("program__unit").get(pk=source_id)
    target = (
        CurriculumVersion.objects.select_for_update()
        .select_related("program__unit")
        .get(pk=target_id)
    )
    require(actor, "learning_outcomes.add_learningoutcome", target.program.unit)
    if target.program_id != source.program_id:
        raise ValidationError(_("Both versions must belong to the same program."))
    if target.status != VersionStatus.DRAFT:
        raise ValidationError(_("Outcomes can only be copied into a draft version."))
    if LearningOutcome.objects.filter(curriculum_version=target).exists():
        raise ValidationError(_("The target version already has outcomes."))
    from apps.curriculum.models import Course

    courses = {c.code: c for c in Course.objects.filter(version=target)}
    copied: dict[int, LearningOutcome] = {}
    skipped: list[str] = []
    for o in LearningOutcome.objects.filter(curriculum_version=source).select_related("course"):
        course = None
        if o.course is not None:
            course = courses.get(o.course.code)
            if course is None:
                skipped.append(o.code)
                continue
        copied[o.pk] = LearningOutcome.objects.create(
            curriculum_version=target,
            kind=o.kind,
            code=o.code,
            description=o.description,
            description_en=o.description_en,
            course=course,
            is_active=o.is_active,
            target=o.target,
        )
    mappings = 0
    for m in OutcomeMapping.objects.filter(raa__curriculum_version=source):
        if m.raa_id in copied and m.rap_id in copied:
            OutcomeMapping.objects.create(raa=copied[m.raa_id], rap=copied[m.rap_id], level=m.level)
            mappings += 1
    alignments = 0
    for a in OutcomeAlignment.objects.filter(outcome__curriculum_version=source):
        if a.outcome_id in copied:
            OutcomeAlignment.objects.create(
                outcome=copied[a.outcome_id],
                framework_node=a.framework_node,
                rationale=a.rationale,
            )
            alignments += 1
    summary = {
        "outcomes": len(copied),
        "mappings": mappings,
        "alignments": alignments,
        "skipped": sorted(skipped),
    }
    audit.record(
        actor=actor,
        action="learning_outcomes.copy",
        entity=target,
        changes={"from": str(source), **summary},
    )
    return summary
