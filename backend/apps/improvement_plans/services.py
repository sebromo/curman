from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import require
from apps.audit import services as audit
from apps.evidence.services import links_for_target
from apps.identity.models import User

from .models import (
    FINAL_ACTION_STATUSES,
    ActionStatus,
    ImprovementAction,
    ImprovementPlan,
    PlanStatus,
    ProgressRecord,
)


def _lock_action(action_id: int) -> ImprovementAction:
    return (
        ImprovementAction.objects.select_for_update()
        .select_related("plan__responsible_unit")
        .get(pk=action_id)
    )


@transaction.atomic
def activate_plan(*, plan_id: int, actor: User) -> ImprovementPlan:
    plan = ImprovementPlan.objects.select_for_update().get(pk=plan_id)
    require(actor, "improvement_plans.change_improvementplan", plan.responsible_unit)
    if plan.status != PlanStatus.DRAFT:
        raise ValidationError(_("Only draft plans can be activated."))
    if not plan.actions.exists():
        raise ValidationError(_("A plan needs at least one action."))
    plan.status = PlanStatus.ACTIVE
    plan.save(update_fields=["status"])
    audit.record(actor=actor, action="plan.activate", entity=plan)
    return plan


@transaction.atomic
def record_progress(*, action_id: int, progress: int, note: str, actor: User) -> ImprovementAction:
    action = _lock_action(action_id)
    require(actor, "improvement_plans.change_improvementaction", action.plan.responsible_unit)
    if action.plan.status != PlanStatus.ACTIVE:
        raise ValidationError(_("Progress can only be recorded on active plans."))
    if action.status in FINAL_ACTION_STATUSES:
        raise ValidationError(_("The action is already finished."))
    if not 0 <= progress <= 100:
        raise ValidationError(_("Progress must be between 0 and 100."))
    action.progress = progress
    if progress == 0:
        action.status = ActionStatus.PENDING
    elif progress < 100:
        action.status = ActionStatus.IN_PROGRESS
    else:
        action.status = ActionStatus.COMPLETED
        if not action.plan.verification_required:
            action.status = ActionStatus.VERIFIED
            action.verified_at = timezone.now()
    action.save()
    ProgressRecord.objects.create(action=action, progress=progress, note=note, recorded_by=actor)
    audit.record(
        actor=actor,
        action="plan.progress",
        entity=action,
        changes={"progress": progress, "status": action.status},
    )
    return action


@transaction.atomic
def verify_action(*, action_id: int, actor: User, observations: str = "") -> ImprovementAction:
    """Completion needs verification, which in turn needs linked supporting evidence."""
    action = _lock_action(action_id)
    require(actor, "improvement_plans.verify_improvementaction", action.plan.responsible_unit)
    if action.status != ActionStatus.COMPLETED:
        raise ValidationError(_("Only completed actions can be verified."))
    if not links_for_target(action).exists():
        raise ValidationError(_("Link at least one evidence version before verifying."))
    action.status = ActionStatus.VERIFIED
    action.verified_by = actor
    action.verified_at = timezone.now()
    action.observations = observations or action.observations
    action.save()
    audit.record(actor=actor, action="plan.verify_action", entity=action)
    return action


@transaction.atomic
def close_plan(*, plan_id: int, actor: User) -> ImprovementPlan:
    plan = ImprovementPlan.objects.select_for_update().get(pk=plan_id)
    require(actor, "improvement_plans.change_improvementplan", plan.responsible_unit)
    if plan.status != PlanStatus.ACTIVE:
        raise ValidationError(_("Only active plans can be closed."))
    if plan.actions.exclude(status__in=FINAL_ACTION_STATUSES).exists():
        raise ValidationError(
            _("All actions must be verified or cancelled before closing the plan.")
        )
    plan.status = PlanStatus.CLOSED
    plan.save(update_fields=["status"])
    audit.record(actor=actor, action="plan.close", entity=plan)
    return plan
