"""Process activities: planning, dependencies, responsibilities and controlled completion."""

from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.evidence.models import EvidenceVersion
from apps.evidence.services import can_access_version
from apps.identity.models import User
from apps.organization import selectors as org_selectors

from .models import (
    OPEN_ACTIVITY_STATUSES,
    ActivityComment,
    ActivityKind,
    ActivityStatus,
    ProcessActivity,
    QualityProcess,
)

PERM_ADD = "quality_processes.add_processactivity"
PERM_CHANGE = "quality_processes.change_processactivity"
PERM_VIEW = "quality_processes.view_processactivity"
A = ActivityStatus
_DONE = (A.DONE, A.CANCELLED)
_PLAN_FIELDS = (
    "title",
    "description",
    "kind",
    "responsible",
    "start_date",
    "due_date",
    "priority",
    "requires_deliverable",
    "requirement",
    "parent",
)


def _check_structure(activity: ProcessActivity, depends_on: list[ProcessActivity]) -> None:
    if activity.parent is not None and activity.parent.process_id != activity.process_id:
        raise ValidationError({"parent": _("The parent activity belongs to another process.")})
    if activity.requirement is not None and activity.requirement.process_id != activity.process_id:
        raise ValidationError({"requirement": _("The requirement belongs to another process.")})
    for dep in depends_on:
        if dep.process_id != activity.process_id:
            raise ValidationError({"depends_on": _("Dependencies must be in the same process.")})
        if activity.pk and dep.pk == activity.pk:
            raise ValidationError({"depends_on": _("An activity cannot depend on itself.")})
    if activity.pk:
        # Reject cycles: none of the new dependencies may (transitively) depend on this one.
        seen: set[int] = set()
        stack = [d.pk for d in depends_on]
        while stack:
            current = stack.pop()
            if current == activity.pk:
                raise ValidationError({"depends_on": _("The dependencies would form a cycle.")})
            if current in seen:
                continue
            seen.add(current)
            stack += list(
                ProcessActivity.depends_on.through.objects.filter(
                    from_processactivity_id=current
                ).values_list("to_processactivity_id", flat=True)
            )


@transaction.atomic
def create_activity(
    *,
    process_id: int,
    data: dict[str, Any],
    actor: User,
    depends_on: list[ProcessActivity] | None = None,
    collaborators: list[Any] | None = None,
    check_permission: bool = True,
) -> ProcessActivity:
    process = QualityProcess.objects.select_for_update().get(pk=process_id)
    if check_permission:
        require(actor, PERM_ADD, process.responsible_unit)
    if process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    activity = ProcessActivity(process=process, created_by=actor)
    for field in (*_PLAN_FIELDS, "source_reference"):
        if field in data:
            setattr(activity, field, data[field])
    if activity.kind == ActivityKind.DELIVERABLE:
        activity.requires_deliverable = True
    _check_structure(activity, depends_on or [])
    activity.full_clean(exclude=["collaborators", "depends_on"])
    activity.save()
    if depends_on:
        activity.depends_on.set(depends_on)
    if collaborators:
        activity.collaborators.set(collaborators)
    audit.record(actor=actor, action="create", entity=activity, changes=audit.snapshot(activity))
    return activity


def _lock(activity_id: int) -> ProcessActivity:
    return (
        ProcessActivity.objects.select_for_update(of=("self",))
        .select_related("process__responsible_unit")
        .get(pk=activity_id)
    )


@transaction.atomic
def update_activity(
    *,
    activity_id: int,
    data: dict[str, Any],
    actor: User,
    depends_on: list[ProcessActivity] | None = None,
    collaborators: list[Any] | None = None,
) -> ProcessActivity:
    activity = _lock(activity_id)
    require(actor, PERM_CHANGE, activity.process.responsible_unit)
    if activity.process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    if activity.status in _DONE:
        raise ValidationError(_("Finished activities cannot be replanned."))
    before = audit.snapshot(activity)
    for field in _PLAN_FIELDS:
        if field in data:
            setattr(activity, field, data[field])
    deps = depends_on if depends_on is not None else list(activity.depends_on.all())
    _check_structure(activity, deps)
    activity.full_clean(exclude=["collaborators", "depends_on"])
    activity.save()
    if depends_on is not None:
        activity.depends_on.set(depends_on)
    if collaborators is not None:
        activity.collaborators.set(collaborators)
    changes = audit.diff(before, audit.snapshot(activity))
    if "responsible_id" in changes:
        audit.record(
            actor=actor, action="quality.reassign_activity", entity=activity, changes=changes
        )
    else:
        audit.record(actor=actor, action="update", entity=activity, changes=changes)
    return activity


def is_involved(activity: ProcessActivity, actor: User) -> bool:
    person = org_selectors.person_for_user(actor)
    if person is None:
        return False
    return (
        activity.responsible_id == person.pk or activity.collaborators.filter(pk=person.pk).exists()
    )


def open_dependencies(activity: ProcessActivity) -> list[str]:
    return [d.title for d in activity.depends_on.exclude(status__in=_DONE)]


@transaction.atomic
def set_status(
    *,
    activity_id: int,
    to_status: str,
    actor: User,
    notes: str = "",
    progress: int | None = None,
    deliverable_version_id: int | None = None,
) -> ProcessActivity:
    """Responsible people and collaborators move their own work; managers (change permission)
    can move any activity. Deliverables go through review: whoever completes cannot approve."""
    activity = _lock(activity_id)
    unit = activity.process.responsible_unit
    manager = has_permission(actor, PERM_CHANGE, unit)
    if not (manager or is_involved(activity, actor)):
        raise PermissionDenied
    if activity.process.is_locked:
        raise ValidationError(_("The process can no longer change."))
    current = activity.status
    if current in _DONE:
        raise ValidationError(_("The activity is already finished."))
    if to_status not in A.values:
        raise ValidationError({"to_status": _("Choose a valid status.")})
    before = audit.snapshot(activity)
    needs_review = activity.requires_deliverable or activity.kind == ActivityKind.DELIVERABLE
    if to_status in (A.IN_PROGRESS, A.DONE, A.AWAITING_REVIEW) and (
        pending := open_dependencies(activity)
    ):
        raise ValidationError(
            _("Finish the activities it depends on first: %(names)s.")
            % {"names": ", ".join(pending)}
        )
    if to_status == A.BLOCKED:
        if not notes.strip():
            raise ValidationError({"notes": _("Explain what blocks the activity.")})
        activity.blocked_reason = notes.strip()
    elif to_status == A.CANCELLED:
        if not manager:
            raise PermissionDenied
        if not notes.strip():
            raise ValidationError({"notes": _("Explain why.")})
        activity.completion_notes = notes.strip()
        activity.completed_at = timezone.now()
    elif to_status == A.AWAITING_REVIEW or (
        to_status == A.DONE and needs_review and current != A.AWAITING_REVIEW
    ):
        if deliverable_version_id is None and activity.deliverable_version_id is None:
            raise ValidationError(
                {"deliverable_version": _("Attach the deliverable (an evidence version).")}
            )
        if deliverable_version_id is not None:
            version = EvidenceVersion.objects.select_related("item__responsible_unit").get(
                pk=deliverable_version_id
            )
            if not can_access_version(actor, version):
                raise PermissionDenied
            activity.deliverable_version = version
        to_status = A.AWAITING_REVIEW if needs_review else A.DONE
        activity.completion_notes = notes.strip()
    elif to_status == A.DONE:
        if current == A.AWAITING_REVIEW:
            if not manager:
                raise PermissionDenied(_("A reviewer must accept the deliverable."))
            if is_involved(activity, actor) and not actor.is_superuser:
                raise PermissionDenied(_("You cannot approve your own deliverable."))
            activity.reviewed_by = actor
        activity.completion_notes = notes.strip() or activity.completion_notes
    elif to_status == A.IN_PROGRESS and current == A.AWAITING_REVIEW:
        if not manager or not notes.strip():
            raise ValidationError({"notes": _("Explain what must change in the deliverable.")})
        activity.completion_notes = notes.strip()
    if to_status != A.BLOCKED:
        activity.blocked_reason = ""
    if to_status == A.DONE:
        activity.progress = 100
        activity.completed_at = timezone.now()
    elif progress is not None:
        activity.progress = max(0, min(100, progress))
    activity.status = to_status
    activity.save()
    audit.record(
        actor=actor,
        action="quality.activity_status",
        entity=activity,
        changes=audit.diff(before, audit.snapshot(activity)),
        context=notes[:200],
    )
    return activity


@transaction.atomic
def add_comment(*, activity_id: int, text: str, actor: User) -> ActivityComment:
    activity = ProcessActivity.objects.select_related("process__responsible_unit").get(
        pk=activity_id
    )
    if not (
        has_permission(actor, PERM_VIEW, activity.process.responsible_unit)
        or is_involved(activity, actor)
    ):
        raise PermissionDenied
    if not text.strip():
        raise ValidationError({"text": _("Write the comment.")})
    comment = ActivityComment.objects.create(activity=activity, text=text.strip(), author=actor)
    audit.record(actor=actor, action="quality.activity_comment", entity=activity)
    return comment


def assigned_to(user: User) -> QuerySet[ProcessActivity]:
    person = org_selectors.person_for_user(user)
    if person is None:
        return ProcessActivity.objects.none()
    return ProcessActivity.objects.filter(
        Q(responsible=person) | Q(collaborators=person)
    ).distinct()


def overdue(
    qs: QuerySet[ProcessActivity] | None = None, today: date | None = None
) -> QuerySet[ProcessActivity]:
    base = qs if qs is not None else ProcessActivity.objects.all()
    day = today or timezone.localdate()
    return base.filter(status__in=[A.PENDING, A.IN_PROGRESS, A.BLOCKED], due_date__lt=day)


def open_activities(qs: QuerySet[ProcessActivity]) -> QuerySet[ProcessActivity]:
    return qs.filter(status__in=OPEN_ACTIVITY_STATUSES)
