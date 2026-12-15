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

from .models import (
    AssessmentCriterion,
    AssessmentInstrument,
    CriterionDescriptor,
    LearningContent,
    LearningOutcome,
    LearningUnit,
    OutcomeAlignment,
    OutcomeAssessment,
    OutcomeMapping,
    PerformanceIndicator,
)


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
    """Copies outcomes, course→program mappings, regulatory alignments and the course design
    (learning units, performance indicators, learning content, assessment instruments, criteria
    and rubric descriptors, with their associations) from a version into a draft of the same
    program (typically one created with "new draft"). Courses are matched by code; records of
    courses that no longer exist are reported, not invented.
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
    if (
        LearningOutcome.objects.filter(curriculum_version=target).exists()
        or LearningUnit.objects.filter(course__version=target).exists()
        or LearningContent.objects.filter(course__version=target).exists()
        or AssessmentInstrument.objects.filter(course__version=target).exists()
    ):
        raise ValidationError(_("The target version already has outcomes or course design."))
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
            scope=o.scope,
            code=o.code,
            description=o.description,
            description_en=o.description_en,
            course=course,
            is_active=o.is_active,
            target=o.target,
        )
    mappings = 0
    for m in OutcomeMapping.objects.filter(course_outcome__curriculum_version=source):
        if m.course_outcome_id in copied and m.program_outcome_id in copied:
            OutcomeMapping.objects.create(
                course_outcome=copied[m.course_outcome_id],
                program_outcome=copied[m.program_outcome_id],
                level=m.level,
            )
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
    design = _copy_course_design(source, courses, copied)
    summary = {
        "outcomes": len(copied),
        "mappings": mappings,
        "alignments": alignments,
        **design,
        "skipped": sorted(skipped),
    }
    audit.record(
        actor=actor,
        action="learning_outcomes.copy",
        entity=target,
        changes={"from": str(source), **summary},
    )
    return summary


def _copy_course_design(
    source: CurriculumVersion, courses: dict[str, Any], outcomes: dict[int, LearningOutcome]
) -> dict[str, int]:
    """Copies the course-level design of `source` into the matching courses (by code)."""
    contents: dict[int, LearningContent] = {}
    for c in LearningContent.objects.filter(course__version=source).select_related("course"):
        course = courses.get(c.course.code)
        if course is not None:
            contents[c.pk] = LearningContent.objects.create(
                course=course,
                title=c.title,
                title_en=c.title_en,
                description=c.description,
                dimension=c.dimension,
                position=c.position,
            )
    units = 0
    indicators: dict[int, PerformanceIndicator] = {}
    for u in (
        LearningUnit.objects.filter(course__version=source)
        .select_related("course")
        .prefetch_related("outcomes", "indicators__contents")
    ):
        course = courses.get(u.course.code)
        if course is None:
            continue
        unit = LearningUnit.objects.create(
            course=course,
            code=u.code,
            name=u.name,
            name_en=u.name_en,
            description=u.description,
            position=u.position,
        )
        unit.outcomes.set([outcomes[o.pk] for o in u.outcomes.all() if o.pk in outcomes])
        units += 1
        for i in u.indicators.all():
            indicator = PerformanceIndicator.objects.create(
                unit=unit,
                code=i.code,
                statement=i.statement,
                statement_en=i.statement_en,
                position=i.position,
            )
            indicator.contents.set([contents[c.pk] for c in i.contents.all() if c.pk in contents])
            indicators[i.pk] = indicator
    instruments = 0
    for ins in (
        AssessmentInstrument.objects.filter(course__version=source)
        .select_related("course")
        .prefetch_related("criteria__indicators", "criteria__descriptors")
    ):
        course = courses.get(ins.course.code)
        if course is None:
            continue
        instrument = AssessmentInstrument.objects.create(
            course=course,
            name=ins.name,
            name_en=ins.name_en,
            instrument_type=ins.instrument_type,
            method=ins.method,
            scale=ins.scale,
            description=ins.description,
            position=ins.position,
        )
        instruments += 1
        for cr in ins.criteria.all():
            criterion = AssessmentCriterion.objects.create(
                instrument=instrument,
                statement=cr.statement,
                statement_en=cr.statement_en,
                position=cr.position,
            )
            criterion.indicators.set(
                [indicators[i.pk] for i in cr.indicators.all() if i.pk in indicators]
            )
            for d in cr.descriptors.all():
                CriterionDescriptor.objects.create(
                    criterion=criterion,
                    level_id=d.level_id,
                    description=d.description,
                    description_en=d.description_en,
                )
    return {
        "units": units,
        "indicators": len(indicators),
        "contents": len(contents),
        "instruments": instruments,
    }
