"""Objectives, outcome measurements, deliverables and effectiveness evaluation.

The three dimensions are recorded and reported separately:
A. execution — action progress and verification (services.py);
B. deliverables — the expected product, submitted as an evidence version and accepted;
C. effectiveness — measured change against baseline and target, judged in an approved
   evaluation. Completing actions never sets effectiveness."""

from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.evidence.models import EvidenceVersion
from apps.evidence.services import can_access_version
from apps.identity.models import User

from .models import (
    FINAL_ACTION_STATUSES,
    ActionStatus,
    DeliverableStatus,
    Direction,
    EffectivenessEvaluation,
    EffectivenessJudgment,
    ImprovementAction,
    ImprovementObjective,
    ImprovementPlan,
    OutcomeMeasurement,
    PlanStatus,
)

PERM_PLAN = "improvement_plans.change_improvementplan"
PERM_MEASURE = "improvement_plans.add_outcomemeasurement"
PERM_EVALUATE = "improvement_plans.add_effectivenessevaluation"
PERM_APPROVE = "improvement_plans.approve_effectivenessevaluation"
PERM_VERIFY = "improvement_plans.verify_improvementaction"
_OBJECTIVE_FIELDS = (
    "description",
    "source_finding",
    "expected_outcome",
    "indicator",
    "unit_of_measure",
    "direction",
    "baseline_value",
    "baseline_date",
    "baseline_description",
    "target_value",
    "target_date",
    "follow_up_frequency",
    "position",
)


def _open_plan(plan_id: int) -> ImprovementPlan:
    plan = (
        ImprovementPlan.objects.select_for_update(of=("self",))
        .select_related("responsible_unit")
        .get(pk=plan_id)
    )
    if plan.status in (PlanStatus.CLOSED, PlanStatus.CANCELLED):
        raise ValidationError(_("The plan is closed."))
    return plan


@transaction.atomic
def add_objective(
    *, plan_id: int, data: dict[str, Any], actor: User, replaces_id: int | None = None
) -> ImprovementObjective:
    plan = _open_plan(plan_id)
    require(actor, PERM_PLAN, plan.responsible_unit)
    objective = ImprovementObjective(plan=plan, created_by=actor)
    for field in _OBJECTIVE_FIELDS:
        if field in data:
            setattr(objective, field, data[field])
    if replaces_id is not None:
        replaced = ImprovementObjective.objects.get(pk=replaces_id)
        if replaced.plan_id != plan.pk:
            raise ValidationError(_("The replaced objective belongs to another plan."))
        objective.replaces = replaced
    if objective.direction != Direction.QUALITATIVE and (
        objective.baseline_value is None or objective.target_value is None
    ):
        raise ValidationError(
            {"target_value": _("A measurable objective needs a baseline and a target.")}
        )
    objective.full_clean()
    objective.save()
    audit.record(actor=actor, action="create", entity=objective, changes=audit.snapshot(objective))
    return objective


@transaction.atomic
def update_objective(
    *, objective_id: int, data: dict[str, Any], actor: User
) -> ImprovementObjective:
    objective = ImprovementObjective.objects.select_for_update().get(pk=objective_id)
    plan = _open_plan(objective.plan_id)
    require(actor, PERM_PLAN, plan.responsible_unit)
    if objective.measurements.exists():
        locked = {"baseline_value", "baseline_date", "target_value", "direction", "indicator"}
        changed = [f for f in locked if f in data and data[f] != getattr(objective, f)]
        if changed:
            raise ValidationError(
                _("Baseline, target and direction are fixed once follow-up has started.")
            )
    before = audit.snapshot(objective)
    for field in _OBJECTIVE_FIELDS:
        if field in data:
            setattr(objective, field, data[field])
    objective.full_clean()
    objective.save()
    audit.record(
        actor=actor,
        action="update",
        entity=objective,
        changes=audit.diff(before, audit.snapshot(objective)),
    )
    return objective


@transaction.atomic
def record_measurement(
    *,
    objective_id: int,
    measured_on: date,
    actor: User,
    value: Any = None,
    qualitative_result: str = "",
    notes: str = "",
    evidence_version_id: int | None = None,
) -> OutcomeMeasurement:
    objective = ImprovementObjective.objects.select_related("plan__responsible_unit").get(
        pk=objective_id
    )
    require(actor, PERM_MEASURE, objective.plan.responsible_unit)
    if objective.plan.status != PlanStatus.ACTIVE:
        raise ValidationError(_("Measurements are recorded on active plans."))
    if measured_on > timezone.localdate():
        raise ValidationError({"measured_on": _("A measurement cannot be in the future.")})
    if objective.direction != Direction.QUALITATIVE and value is None:
        raise ValidationError({"value": _("Record the measured value.")})
    version = None
    if evidence_version_id is not None:
        version = EvidenceVersion.objects.select_related("item__responsible_unit").get(
            pk=evidence_version_id
        )
        if not can_access_version(actor, version):
            raise PermissionDenied
    row = OutcomeMeasurement(
        objective=objective,
        measured_on=measured_on,
        value=value,
        qualitative_result=qualitative_result.strip(),
        notes=notes.strip(),
        evidence_version=version,
        recorded_by=actor,
    )
    row.full_clean()
    row.save()
    audit.record(
        actor=actor,
        action="improvement.measurement",
        entity=objective,
        changes={"value": str(value)},
    )
    return row


def target_reached(objective: ImprovementObjective, value: Any) -> bool | None:
    """Whether a measured value meets the target in the objective's direction. Informative:
    the evaluation decides effectiveness."""
    if value is None or objective.target_value is None:
        return None
    if objective.direction == Direction.INCREASE:
        return bool(value >= objective.target_value)
    if objective.direction == Direction.DECREASE:
        return bool(value <= objective.target_value)
    if objective.direction == Direction.MAINTAIN:
        return bool(value >= objective.target_value)
    return None


@transaction.atomic
def submit_deliverable(
    *, action_id: int, version_id: int, actor: User, notes: str = ""
) -> ImprovementAction:
    action = (
        ImprovementAction.objects.select_for_update(of=("self",))
        .select_related("plan__responsible_unit")
        .get(pk=action_id)
    )
    require(actor, "improvement_plans.change_improvementaction", action.plan.responsible_unit)
    if action.deliverable_status in (DeliverableStatus.NOT_APPLICABLE, DeliverableStatus.ACCEPTED):
        raise ValidationError(_("The action does not expect a deliverable now."))
    version = EvidenceVersion.objects.select_related("item__responsible_unit").get(pk=version_id)
    if not can_access_version(actor, version):
        raise PermissionDenied
    action.deliverable_version = version
    action.deliverable_status = DeliverableStatus.SUBMITTED
    action.deliverable_notes = notes.strip()
    action.save()
    audit.record(
        actor=actor,
        action="improvement.deliverable_submitted",
        entity=action,
        changes={"version": version.pk},
    )
    return action


@transaction.atomic
def review_deliverable(
    *, action_id: int, accept: bool, actor: User, notes: str = ""
) -> ImprovementAction:
    action = (
        ImprovementAction.objects.select_for_update(of=("self",))
        .select_related("plan__responsible_unit")
        .get(pk=action_id)
    )
    require(actor, PERM_VERIFY, action.plan.responsible_unit)
    if action.deliverable_status != DeliverableStatus.SUBMITTED:
        raise ValidationError(_("No deliverable is waiting for review."))
    if not accept and not notes.strip():
        raise ValidationError({"notes": _("Explain why the deliverable is rejected.")})
    action.deliverable_status = DeliverableStatus.ACCEPTED if accept else DeliverableStatus.REJECTED
    action.deliverable_notes = notes.strip() or action.deliverable_notes
    action.save()
    audit.record(
        actor=actor,
        action="improvement.deliverable_reviewed",
        entity=action,
        changes={"status": action.deliverable_status},
    )
    return action


@transaction.atomic
def evaluate(*, objective_id: int, data: dict[str, Any], actor: User) -> EffectivenessEvaluation:
    objective = ImprovementObjective.objects.select_related("plan__responsible_unit").get(
        pk=objective_id
    )
    require(actor, PERM_EVALUATE, objective.plan.responsible_unit)
    problems: dict[str, str] = {}
    for field in ("methodology", "analysis"):
        if not str(data.get(field, "")).strip():
            problems[field] = _("This field is required.")
    if data.get("judgment") in (None, "", EffectivenessJudgment.NOT_EVALUATED):
        problems["judgment"] = _("Record the effectiveness judgment.")
    if problems:
        raise ValidationError(problems)
    if (
        data["judgment"] != EffectivenessJudgment.INCONCLUSIVE
        and not objective.measurements.exists()
    ):
        raise ValidationError(
            _("Record at least one follow-up measurement before judging effectiveness.")
        )
    row = EffectivenessEvaluation(objective=objective, evaluator=actor, **data)
    row.full_clean()
    row.save()
    audit.record(actor=actor, action="create", entity=row, changes=audit.snapshot(row))
    return row


@transaction.atomic
def approve_evaluation(*, evaluation_id: int, actor: User) -> EffectivenessEvaluation:
    row = (
        EffectivenessEvaluation.objects.select_for_update(of=("self",))
        .select_related("objective__plan__responsible_unit")
        .get(pk=evaluation_id)
    )
    require(actor, PERM_APPROVE, row.objective.plan.responsible_unit)
    if row.status != "draft":
        raise ValidationError(_("The evaluation is already approved."))
    if row.evaluator_id == actor.pk and not actor.is_superuser:
        raise PermissionDenied(_("The evaluator cannot approve their own evaluation."))
    row.status = "approved"
    row.approved_by = actor
    row.approved_at = timezone.now()
    row.save()
    ImprovementObjective.objects.filter(pk=row.objective_id).update(effectiveness=row.judgment)
    audit.record(
        actor=actor,
        action="improvement.approve_effectiveness",
        entity=row,
        changes={"judgment": row.judgment, "decision": row.decision},
    )
    return row


def plan_dimensions(plan: ImprovementPlan) -> dict[str, Any]:
    """The three dimensions, reported side by side and never combined into one number."""
    actions = plan.actions.all()
    by_status = {r["status"]: r["n"] for r in actions.values("status").annotate(n=Count("id"))}
    total = sum(by_status.values())
    counted = total - by_status.get(ActionStatus.CANCELLED, 0)
    deliverables = actions.exclude(deliverable_status=DeliverableStatus.NOT_APPLICABLE)
    deliverable_counts = {
        r["deliverable_status"]: r["n"]
        for r in deliverables.values("deliverable_status").annotate(n=Count("id"))
    }
    objectives = list(plan.goals.prefetch_related("measurements"))
    effectiveness = {
        r["effectiveness"]: r["n"]
        for r in plan.goals.values("effectiveness").annotate(n=Count("id"))
    }
    rows = []
    for o in objectives:
        last = max(o.measurements.all(), key=lambda m: (m.measured_on, m.pk), default=None)
        rows.append(
            {
                "id": o.pk,
                "description": o.description,
                "direction": o.direction,
                "baseline": None if o.baseline_value is None else str(o.baseline_value),
                "target": None if o.target_value is None else str(o.target_value),
                "latest": None if last is None or last.value is None else str(last.value),
                "latest_on": None if last is None else last.measured_on.isoformat(),
                "target_reached": target_reached(o, last.value if last else None),
                "effectiveness": o.effectiveness,
            }
        )
    return {
        "execution": {
            "actions": total,
            "by_status": by_status,
            "verified": by_status.get(ActionStatus.VERIFIED, 0),
            "verified_percent": round(100 * by_status.get(ActionStatus.VERIFIED, 0) / counted, 1)
            if counted
            else None,
            "overdue": actions.filter(deadline__lt=timezone.localdate())
            .exclude(status__in=FINAL_ACTION_STATUSES)
            .count(),
        },
        "deliverables": {
            "expected": deliverables.count(),
            "by_status": deliverable_counts,
            "accepted": deliverable_counts.get(DeliverableStatus.ACCEPTED, 0),
        },
        "effectiveness": {
            "objectives": len(objectives),
            "by_judgment": effectiveness,
            "evaluated": len(objectives)
            - effectiveness.get(EffectivenessJudgment.NOT_EVALUATED, 0),
            "objectives_detail": rows,
        },
    }


def dimensions_for(plan_ids: set[int]) -> list[dict[str, Any]]:
    """Public read for other modules' reports."""
    return [
        {"id": p.pk, "name": str(p), "dimensions": plan_dimensions(p)}
        for p in ImprovementPlan.objects.filter(pk__in=plan_ids).order_by("pk")
    ]


def close_blockers(plan: ImprovementPlan) -> list[str]:
    problems: list[str] = []
    pending_eval = plan.goals.filter(effectiveness=EffectivenessJudgment.NOT_EVALUATED).count()
    if pending_eval:
        problems.append(
            _("%(count)s objectives have no approved effectiveness evaluation.")
            % {"count": pending_eval}
        )
    if plan.actions.filter(
        Q(deliverable_status=DeliverableStatus.PENDING)
        | Q(deliverable_status=DeliverableStatus.SUBMITTED),
        ~Q(status=ActionStatus.CANCELLED),
    ).exists():
        problems.append(_("Some deliverables are not reviewed yet."))
    return problems
