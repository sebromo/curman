"""Meeting use cases. Scope: the committee's responsible unit."""

from datetime import date, timedelta
from typing import Any

from django.apps import apps as django_apps
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors
from apps.organization.models import Committee
from apps.quality_processes import activity_services

from .models import (
    AgendaItem,
    Attendance,
    AttendanceStatus,
    Commitment,
    CommitmentStatus,
    Meeting,
    MeetingDecision,
    MeetingStatus,
    MinutesStatus,
)

PERM_ADD = "governance.add_meeting"
PERM_CHANGE = "governance.change_meeting"
PERM_APPROVE = "governance.approve_minutes"


def _users(person_ids: list[int]) -> list[User]:
    ids = [uid for pid in person_ids for uid in org_selectors.users_for_person(pid)]
    return list(User.objects.filter(pk__in=ids))


def _lock(meeting_id: int) -> Meeting:
    return (
        Meeting.objects.select_for_update(of=("self",))
        .select_related("committee__responsible_unit")
        .get(pk=meeting_id)
    )


def _editable(meeting: Meeting) -> None:
    if meeting.is_locked:
        raise ValidationError(_("The minutes are approved; the meeting record is closed."))


@transaction.atomic
def schedule_meeting(*, data: dict[str, Any], actor: User) -> Meeting:
    committee: Committee = data["committee"]
    require(actor, PERM_ADD, committee.responsible_unit)
    if not committee.is_active:
        raise ValidationError({"committee": _("The committee is inactive.")})
    process = data.get("process")
    if process is not None and not has_permission(
        actor, "quality_processes.view_qualityprocess", process.responsible_unit
    ):
        raise PermissionDenied
    if process is not None and process.is_archived:
        raise ValidationError({"process": _("The process is archived; its record is read-only.")})
    meeting = Meeting(created_by=actor, **data)
    meeting.full_clean()
    meeting.save()
    members = list(
        committee.memberships.filter(
            start_date__lte=meeting.scheduled_start.date(),
        )
        .exclude(end_date__lt=meeting.scheduled_start.date())
        .values_list("person_id", flat=True)
    )
    for person_id in sorted(set(members)):
        Attendance.objects.create(meeting=meeting, person_id=person_id)
    notifications.notify(
        recipients=_users(members),
        kind="meeting",
        title=gettext_lazy("Meeting invitation: %(title)s") % {"title": meeting.title},
        body=f"{meeting.scheduled_start:%Y-%m-%d %H:%M} {meeting.location}".strip(),
        link=f"/governance?meeting={meeting.pk}",
        entity=meeting,
        dedupe_key=f"meeting-invite:{meeting.pk}",
    )
    audit.record(actor=actor, action="create", entity=meeting, changes=audit.snapshot(meeting))
    return meeting


@transaction.atomic
def update_meeting(*, meeting_id: int, data: dict[str, Any], actor: User) -> Meeting:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    before = audit.snapshot(meeting)
    for field in ("title", "scheduled_start", "scheduled_end", "location"):
        if field in data:
            setattr(meeting, field, data[field])
    meeting.full_clean()
    meeting.save()
    audit.record(
        actor=actor,
        action="update",
        entity=meeting,
        changes=audit.diff(before, audit.snapshot(meeting)),
    )
    return meeting


@transaction.atomic
def set_meeting_status(*, meeting_id: int, status: str, actor: User, reason: str = "") -> Meeting:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    if meeting.status != MeetingStatus.SCHEDULED:
        raise ValidationError(_("Only scheduled meetings can change status."))
    if status == MeetingStatus.CANCELLED:
        if not reason.strip():
            raise ValidationError({"reason": _("Explain why.")})
        meeting.cancellation_reason = reason.strip()
    elif status == MeetingStatus.HELD:
        if meeting.scheduled_start > timezone.now():
            raise ValidationError(_("A meeting cannot be marked as held before it starts."))
    else:
        raise ValidationError({"status": _("Choose held or cancelled.")})
    meeting.status = status
    meeting.save()
    audit.record(
        actor=actor, action="governance.meeting_status", entity=meeting, changes={"status": status}
    )
    return meeting


@transaction.atomic
def record_attendance(
    *, meeting_id: int, rows: list[dict[str, Any]], actor: User
) -> list[Attendance]:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    result = []
    for row in rows:
        if row["status"] not in AttendanceStatus.values:
            raise ValidationError({"status": _("Choose a valid attendance status.")})
        attendance, _created = Attendance.objects.update_or_create(
            meeting=meeting,
            person_id=row["person"],
            defaults={"status": row["status"], "role": row.get("role", "")},
        )
        result.append(attendance)
    audit.record(
        actor=actor,
        action="governance.attendance",
        entity=meeting,
        changes={"rows": [[r["person"], r["status"]] for r in rows]},
    )
    return result


@transaction.atomic
def add_agenda_item(*, meeting_id: int, data: dict[str, Any], actor: User) -> AgendaItem:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    requirement = data.get("requirement")
    if requirement is not None and (
        meeting.process_id is None or requirement.process_id != meeting.process_id
    ):
        raise ValidationError(
            {"requirement": _("The requirement must belong to the meeting's process.")}
        )
    item = AgendaItem(meeting=meeting, **data)
    item.full_clean()
    item.save()
    audit.record(actor=actor, action="create", entity=item, changes=audit.snapshot(item))
    return item


@transaction.atomic
def save_minutes(*, meeting_id: int, minutes: str, actor: User) -> Meeting:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    if meeting.status != MeetingStatus.HELD:
        raise ValidationError(_("Mark the meeting as held before writing the minutes."))
    meeting.minutes = minutes.strip()
    meeting.minutes_status = MinutesStatus.DRAFT
    meeting.save()
    audit.record(actor=actor, action="governance.save_minutes", entity=meeting)
    return meeting


def _resolve_target(target_type: str, target_id: int) -> tuple[ContentType, Any, Any]:
    targets: dict[str, str] = settings.GOVERNANCE_DECISION_TARGETS
    if target_type not in targets:
        raise ValidationError({"target_type": _("Decisions cannot refer to this type of record.")})
    model = django_apps.get_model(target_type)
    target = model.objects.filter(pk=target_id).first()
    if target is None:
        raise ValidationError({"target_id": _("The record does not exist.")})
    unit = target
    for part in targets[target_type].split("__"):
        unit = getattr(unit, part)
    return ContentType.objects.get_for_model(model), target, unit


@transaction.atomic
def add_decision(
    *,
    meeting_id: int,
    data: dict[str, Any],
    actor: User,
    target_type: str = "",
    target_id: int | None = None,
) -> MeetingDecision:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    if meeting.status != MeetingStatus.HELD:
        raise ValidationError(_("Decisions are recorded for meetings that were held."))
    if not str(data.get("text", "")).strip():
        raise ValidationError({"text": _("Write the decision.")})
    item = data.get("agenda_item")
    if item is not None and item.meeting_id != meeting.pk:
        raise ValidationError({"agenda_item": _("The agenda item belongs to another meeting.")})
    decision = MeetingDecision(meeting=meeting, created_by=actor, **data)
    if target_type:
        if target_id is None:
            raise ValidationError({"target_id": _("Choose the record.")})
        content_type, target, unit = _resolve_target(target_type, target_id)
        perm = f"{content_type.app_label}.view_{content_type.model}"
        if not has_permission(actor, perm, unit):
            raise PermissionDenied
        decision.target_type = content_type
        decision.target_id = target.pk
    decision.full_clean()
    decision.save()
    audit.record(actor=actor, action="create", entity=decision, changes=audit.snapshot(decision))
    return decision


@transaction.atomic
def add_commitment(*, meeting_id: int, data: dict[str, Any], actor: User) -> Commitment:
    meeting = _lock(meeting_id)
    require(actor, PERM_CHANGE, meeting.committee.responsible_unit)
    _editable(meeting)
    if meeting.status != MeetingStatus.HELD:
        raise ValidationError(_("Commitments are recorded for meetings that were held."))
    decision = data.get("decision")
    if decision is not None and decision.meeting_id != meeting.pk:
        raise ValidationError({"decision": _("The decision belongs to another meeting.")})
    commitment = Commitment(meeting=meeting, created_by=actor, **data)
    commitment.full_clean()
    commitment.save()
    notifications.notify(
        recipients=_users([commitment.responsible_id]),
        kind="assignment",
        title=gettext_lazy("New commitment from %(meeting)s") % {"meeting": meeting.title},
        body=commitment.description[:500],
        link=f"/governance?meeting={meeting.pk}",
        entity=commitment,
        dedupe_key=f"commitment:{commitment.pk}",
    )
    audit.record(
        actor=actor, action="create", entity=commitment, changes=audit.snapshot(commitment)
    )
    return commitment


@transaction.atomic
def approve_minutes(*, meeting_id: int, actor: User) -> Meeting:
    meeting = _lock(meeting_id)
    require(actor, PERM_APPROVE, meeting.committee.responsible_unit)
    if meeting.minutes_status != MinutesStatus.DRAFT or not meeting.minutes.strip():
        raise ValidationError(_("Write the minutes before approving them."))
    if not meeting.attendance.filter(status=AttendanceStatus.PRESENT).exists():
        raise ValidationError(_("Record who attended before approving the minutes."))
    meeting.minutes_status = MinutesStatus.APPROVED
    meeting.minutes_approved_by = actor
    meeting.minutes_approved_at = timezone.now()
    meeting.save()
    audit.record(actor=actor, action="governance.approve_minutes", entity=meeting)
    return meeting


def _is_responsible(commitment: Commitment, actor: User) -> bool:
    person = org_selectors.person_for_user(actor)
    return person is not None and person.pk == commitment.responsible_id


@transaction.atomic
def set_commitment_status(
    *, commitment_id: int, status: str, actor: User, notes: str = ""
) -> Commitment:
    """Follow-up continues after the minutes are approved: only the status changes."""
    commitment = (
        Commitment.objects.select_for_update(of=("self",))
        .select_related("meeting__committee__responsible_unit")
        .get(pk=commitment_id)
    )
    manager = has_permission(actor, PERM_CHANGE, commitment.meeting.committee.responsible_unit)
    if not (manager or _is_responsible(commitment, actor)):
        raise PermissionDenied
    if commitment.status in (CommitmentStatus.DONE, CommitmentStatus.CANCELLED):
        raise ValidationError(_("The commitment is already closed."))
    if status not in CommitmentStatus.values:
        raise ValidationError({"status": _("Choose a valid status.")})
    if status == CommitmentStatus.CANCELLED and (not manager or not notes.strip()):
        raise ValidationError({"notes": _("Only coordinators can cancel, with a reason.")})
    if status == CommitmentStatus.DONE and not notes.strip():
        raise ValidationError({"notes": _("Describe how the commitment was fulfilled.")})
    commitment.status = status
    commitment.completion_notes = notes.strip() or commitment.completion_notes
    if status in (CommitmentStatus.DONE, CommitmentStatus.CANCELLED):
        commitment.completed_at = timezone.now()
    commitment.save()
    audit.record(
        actor=actor,
        action="governance.commitment_status",
        entity=commitment,
        changes={"status": status},
        context=notes[:200],
    )
    return commitment


@transaction.atomic
def commitment_to_activity(*, commitment_id: int, actor: User) -> Commitment:
    """Turn a commitment into a tracked activity of the meeting's process."""
    commitment = (
        Commitment.objects.select_for_update(of=("self",))
        .select_related("meeting__process", "meeting__committee__responsible_unit")
        .get(pk=commitment_id)
    )
    process = commitment.meeting.process
    if process is None:
        raise ValidationError(_("The meeting is not linked to a quality process."))
    if commitment.activity_id is not None:
        raise ValidationError(_("The commitment already has an activity."))
    require(actor, activity_services.PERM_ADD, process.responsible_unit)
    activity = activity_services.create_activity(
        process_id=process.pk,
        data={
            "title": commitment.description[:300],
            "description": commitment.description,
            "responsible": commitment.responsible,
            "due_date": commitment.due_date,
            "source_reference": f"governance.commitment:{commitment.pk}",
        },
        actor=actor,
    )
    Commitment.objects.filter(pk=commitment.pk).update(activity=activity)
    commitment.refresh_from_db()
    audit.record(
        actor=actor,
        action="governance.commitment_to_activity",
        entity=commitment,
        changes={"activity": activity.pk},
    )
    return commitment


def commitments_for(user: User) -> Any:
    person = org_selectors.person_for_user(user)
    if person is None:
        return Commitment.objects.none()
    return Commitment.objects.filter(responsible=person)


def due_soon(days: int, today: date | None = None) -> Any:
    day = today or timezone.localdate()
    return Commitment.objects.filter(
        status__in=[CommitmentStatus.OPEN, CommitmentStatus.IN_PROGRESS],
        due_date__lte=day + timedelta(days=days),
    )
