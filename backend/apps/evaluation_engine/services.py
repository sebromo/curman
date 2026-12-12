from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.identity.models import User

from . import calculation
from .models import (
    Evaluation,
    EvaluationCriterion,
    EvaluationModel,
    EvaluationResult,
    EvaluationScore,
    EvaluationStatus,
    EvaluatorAssignment,
    ModelStatus,
    ResultBand,
    ScaleLevel,
)


def validate_model_weights(model: EvaluationModel) -> list[str]:
    """Returns human-readable problems; empty when sibling weights sum to 100 at every level."""
    groups: dict[int | None, list[Decimal]] = defaultdict(list)
    criteria = list(model.criteria.all())
    if not criteria:
        return [_("The model has no criteria.")]
    for c in criteria:
        groups[c.parent_id].append(c.weight)
    names = {c.pk: c.code for c in criteria}
    problems = []
    for parent_id, weights in groups.items():
        if abs(sum(weights) - Decimal(100)) > model.weight_tolerance:
            where = names.get(parent_id, _("top level")) if parent_id else _("top level")
            problems.append(
                _("Weights under %(where)s sum to %(total)s, expected 100.")
                % {"where": where, "total": sum(weights)}
            )
    return problems


def validate_scale(model: EvaluationModel) -> list[str]:
    """Problems with the optional discrete levels and result bands of a model."""
    problems = []
    for level in model.levels.all():
        if not model.scale_min <= level.value <= model.scale_max:
            problems.append(
                _("Scale level %(value)s is outside the scale %(min)s to %(max)s.")
                % {"value": level.value, "min": model.scale_min, "max": model.scale_max}
            )
    previous: ResultBand | None = None
    for band in model.bands.order_by("min_value"):
        if band.min_value < model.scale_min or band.max_value > model.scale_max:
            problems.append(
                _("Result band %(code)s is outside the scale %(min)s to %(max)s.")
                % {"code": band.code, "min": model.scale_min, "max": model.scale_max}
            )
        if previous is not None and band.min_value <= previous.max_value:
            problems.append(
                _("Result bands %(a)s and %(b)s overlap.") % {"a": previous.code, "b": band.code}
            )
        previous = band
    return problems


def band_for(bands: list[ResultBand], total: Decimal | None) -> ResultBand | None:
    if total is None:
        return None
    return next((b for b in bands if b.min_value <= total <= b.max_value), None)


@transaction.atomic
def publish_model(*, model_id: int, actor: User) -> EvaluationModel:
    require(actor, "evaluation_engine.publish_evaluationmodel")
    model = EvaluationModel.objects.select_for_update().get(pk=model_id)
    if model.status != ModelStatus.DRAFT:
        raise ValidationError(_("Only draft models can be published."))
    problems = validate_model_weights(model) + validate_scale(model)
    if problems:
        raise ValidationError(problems)
    model.status = ModelStatus.PUBLISHED
    model.published_at = timezone.now()
    model.published_by = actor
    model.save()
    audit.record(actor=actor, action="evaluation.publish_model", entity=model)
    return model


@transaction.atomic
def new_model_version(*, model_id: int, actor: User) -> EvaluationModel:
    """Copies a published model into a new draft version (criteria included)."""
    require(actor, "evaluation_engine.add_evaluationmodel")
    source = EvaluationModel.objects.get(pk=model_id)
    latest = EvaluationModel.objects.filter(code=source.code).order_by("-version").first()
    assert latest is not None  # noqa: S101
    draft = EvaluationModel.objects.create(
        code=source.code,
        version=latest.version + 1,
        name=source.name,
        name_en=source.name_en,
        description=source.description,
        framework_version=source.framework_version,
        scale_min=source.scale_min,
        scale_max=source.scale_max,
        decimals=source.decimals,
        missing_policy=source.missing_policy,
        weight_tolerance=source.weight_tolerance,
    )
    mapping: dict[int, EvaluationCriterion] = {}
    for c in source.criteria.order_by("id"):
        mapping[c.pk] = EvaluationCriterion.objects.create(
            model=draft,
            parent=mapping.get(c.parent_id) if c.parent_id else None,
            code=c.code,
            name=c.name,
            name_en=c.name_en,
            weight=c.weight,
            position=c.position,
            framework_node=c.framework_node,
        )
    for level in source.levels.all():
        ScaleLevel.objects.create(
            model=draft,
            value=level.value,
            label=level.label,
            label_en=level.label_en,
            description=level.description,
        )
    for band in source.bands.all():
        ResultBand.objects.create(
            model=draft,
            code=band.code,
            label=band.label,
            label_en=band.label_en,
            min_value=band.min_value,
            max_value=band.max_value,
        )
    audit.record(actor=actor, action="evaluation.new_version", entity=draft)
    return draft


@transaction.atomic
def start_evaluation(
    *, model_id: int, name: str, period: str, subject_unit_id: int, actor: User
) -> Evaluation:
    model = EvaluationModel.objects.get(pk=model_id)
    if model.status != ModelStatus.PUBLISHED:
        raise ValidationError(_("Evaluations require a published model."))
    from apps.organization.models import OrganizationalUnit

    unit = OrganizationalUnit.objects.get(pk=subject_unit_id)
    require(actor, "evaluation_engine.add_evaluation", unit)
    evaluation = Evaluation.objects.create(
        model=model, name=name, period=period, subject_unit=unit, created_by=actor
    )
    audit.record(
        actor=actor, action="evaluation.start", entity=evaluation, changes={"model": str(model)}
    )
    return evaluation


@transaction.atomic
def record_score(
    *,
    evaluation_id: int,
    criterion_id: int,
    value: Decimal | None,
    applicable: bool,
    narrative: str,
    actor: User,
) -> EvaluationScore:
    evaluation = (
        Evaluation.objects.select_for_update()
        .select_related("model", "subject_unit")
        .get(pk=evaluation_id)
    )
    require(actor, "evaluation_engine.change_evaluation", evaluation.subject_unit)
    if evaluation.status != EvaluationStatus.OPEN:
        raise ValidationError(_("The evaluation is closed."))
    criterion = EvaluationCriterion.objects.get(pk=criterion_id)
    if criterion.model_id != evaluation.model_id:
        raise ValidationError(_("The criterion does not belong to the evaluation's model."))
    if criterion.children.exists():
        raise ValidationError(_("Only leaf criteria can be scored."))
    _ensure_assigned(evaluation, criterion, actor)
    if applicable and value is not None:
        if not evaluation.model.scale_min <= value <= evaluation.model.scale_max:
            raise ValidationError(_("The value is outside the model's scale."))
        levels = list(evaluation.model.levels.values_list("value", flat=True))
        if levels and value not in levels:
            raise ValidationError(
                _("The value must be one of the scale levels: %(levels)s.")
                % {"levels": ", ".join(str(v) for v in levels)}
            )
    score, _created = EvaluationScore.objects.update_or_create(
        evaluation=evaluation,
        criterion=criterion,
        defaults={
            "value": value if applicable else None,
            "applicable": applicable,
            "narrative": narrative,
            "evaluator": actor,
        },
    )
    audit.record(
        actor=actor,
        action="evaluation.score",
        entity=score,
        changes={"criterion": criterion.code, "value": str(value), "applicable": applicable},
    )
    return score


def _ensure_assigned(evaluation: Evaluation, criterion: EvaluationCriterion, actor: User) -> None:
    active = evaluation.assignments.filter(is_active=True)
    if not active.exists():
        return  # no assignments: anyone with change permission on the unit may score
    covered: set[int | None] = {None}
    node: EvaluationCriterion | None = criterion
    while node is not None:
        covered.add(node.pk)
        node = node.parent
    ids = list(active.filter(evaluator=actor).values_list("criterion_id", flat=True))
    if not any(cid in covered for cid in ids):
        raise ValidationError(_("You are not assigned to evaluate this criterion."))


@transaction.atomic
def assign_evaluator(
    *, evaluation_id: int, evaluator_id: int, criterion_id: int | None, actor: User
) -> EvaluatorAssignment:
    evaluation = (
        Evaluation.objects.select_for_update().select_related("subject_unit").get(pk=evaluation_id)
    )
    require(actor, "evaluation_engine.assign_evaluator", evaluation.subject_unit)
    if evaluation.status != EvaluationStatus.OPEN:
        raise ValidationError(_("The evaluation is closed."))
    evaluator = User.objects.get(pk=evaluator_id)
    if not evaluator.is_active:
        raise ValidationError(_("Inactive users cannot be assigned."))
    from apps.access_control.services import has_permission

    if not has_permission(
        evaluator, "evaluation_engine.change_evaluation", evaluation.subject_unit
    ):
        raise ValidationError(_("The user has no permission to score evaluations for this unit."))
    criterion = None
    if criterion_id is not None:
        criterion = EvaluationCriterion.objects.get(pk=criterion_id)
        if criterion.model_id != evaluation.model_id:
            raise ValidationError(_("The criterion does not belong to the evaluation's model."))
    if EvaluatorAssignment.objects.filter(
        evaluation=evaluation, evaluator=evaluator, criterion=criterion, is_active=True
    ).exists():
        raise ValidationError(_("This assignment already exists."))
    assignment = EvaluatorAssignment.objects.create(
        evaluation=evaluation, evaluator=evaluator, criterion=criterion, assigned_by=actor
    )
    audit.record(
        actor=actor,
        action="evaluation.assign",
        entity=assignment,
        changes={"evaluator": evaluator.username, "criterion": criterion and criterion.code},
    )
    return assignment


@transaction.atomic
def end_assignment(*, assignment_id: int, actor: User) -> EvaluatorAssignment:
    assignment = (
        EvaluatorAssignment.objects.select_for_update()
        .select_related("evaluation__subject_unit")
        .get(pk=assignment_id)
    )
    require(actor, "evaluation_engine.assign_evaluator", assignment.evaluation.subject_unit)
    if not assignment.is_active:
        raise ValidationError(_("The assignment has already ended."))
    assignment.is_active = False
    assignment.ended_at = timezone.now()
    assignment.save(update_fields=["is_active", "ended_at"])
    audit.record(actor=actor, action="evaluation.unassign", entity=assignment)
    return assignment


def _compute(evaluation: Evaluation) -> tuple[calculation.CalculationOutput, dict[str, Any]]:
    model = evaluation.model
    criteria = list(model.criteria.all())
    scores = {s.criterion_id: s for s in evaluation.scores.all()}
    inputs = [
        calculation.CriterionInput(c.pk, c.parent_id, c.code, c.name, c.weight) for c in criteria
    ]
    score_inputs = {k: calculation.ScoreInput(s.value, s.applicable) for k, s in scores.items()}
    try:
        output = calculation.calculate(
            criteria=inputs,
            scores=score_inputs,
            scale_min=model.scale_min,
            scale_max=model.scale_max,
            missing_policy=model.missing_policy,
        )
    except calculation.MissingScoresError as exc:
        raise ValidationError(
            _("Missing scores: %(codes)s.") % {"codes": ", ".join(exc.codes)}
        ) from exc
    snapshot = {
        "calculation_version": calculation.CALCULATION_VERSION,
        "model": {
            "code": model.code,
            "version": model.version,
            "scale_min": str(model.scale_min),
            "scale_max": str(model.scale_max),
            "decimals": model.decimals,
            "missing_policy": model.missing_policy,
        },
        "criteria": [
            {
                "id": c.pk,
                "code": c.code,
                "name": c.name,
                "parent": c.parent_id,
                "weight": str(c.weight),
            }
            for c in criteria
        ],
        "scores": [
            {
                "criterion": k,
                "value": None if s.value is None else str(s.value),
                "applicable": s.applicable,
                "narrative": s.narrative,
            }
            for k, s in scores.items()
        ],
        "levels": [
            {"value": str(lv.value), "label": lv.label, "description": lv.description}
            for lv in model.levels.all()
        ],
        "bands": [
            {
                "code": b.code,
                "label": b.label,
                "min": str(b.min_value),
                "max": str(b.max_value),
            }
            for b in model.bands.all()
        ],
        "nodes": calculation.explain(output, model.decimals),
    }
    return output, snapshot


def _store_result(
    evaluation: Evaluation, actor: User, *, final: bool, reason: str
) -> EvaluationResult:
    output, snapshot = _compute(evaluation)
    total = (
        None
        if output.total is None
        else calculation.quantize(output.total, evaluation.model.decimals)
    )
    snapshot["total"] = None if total is None else str(total)
    band = band_for(list(evaluation.model.bands.all()), total)
    snapshot["band"] = None if band is None else {"code": band.code, "label": band.label}
    sequence = (
        evaluation.results.order_by("-sequence").values_list("sequence", flat=True).first() or 0
    ) + 1
    return EvaluationResult.objects.create(
        evaluation=evaluation,
        sequence=sequence,
        total=total,
        snapshot=snapshot,
        is_final=final,
        reason=reason,
        calculated_by=actor,
    )


@transaction.atomic
def calculate_result(*, evaluation_id: int, actor: User, reason: str = "") -> EvaluationResult:
    """Provisional calculation while open; an explicit, authorized recalculation once closed."""
    evaluation = (
        Evaluation.objects.select_for_update()
        .select_related("model", "subject_unit")
        .get(pk=evaluation_id)
    )
    if evaluation.status == EvaluationStatus.CLOSED:
        require(actor, "evaluation_engine.recalculate_evaluation", evaluation.subject_unit)
        if not reason.strip():
            raise ValidationError(_("A reason is required to recalculate a closed evaluation."))
    else:
        require(actor, "evaluation_engine.change_evaluation", evaluation.subject_unit)
    result = _store_result(evaluation, actor, final=False, reason=reason)
    audit.record(
        actor=actor,
        action="evaluation.calculate",
        entity=result,
        changes={"total": str(result.total)},
    )
    return result


@transaction.atomic
def close_evaluation(*, evaluation_id: int, actor: User) -> EvaluationResult:
    evaluation = (
        Evaluation.objects.select_for_update()
        .select_related("model", "subject_unit")
        .get(pk=evaluation_id)
    )
    require(actor, "evaluation_engine.close_evaluation", evaluation.subject_unit)
    if evaluation.status != EvaluationStatus.OPEN:
        raise ValidationError(_("The evaluation is already closed."))
    result = _store_result(evaluation, actor, final=True, reason="")
    evaluation.status = EvaluationStatus.CLOSED
    evaluation.closed_at = timezone.now()
    evaluation.save(update_fields=["status", "closed_at"])
    audit.record(
        actor=actor,
        action="evaluation.close",
        entity=evaluation,
        changes={"total": str(result.total)},
    )
    return result
