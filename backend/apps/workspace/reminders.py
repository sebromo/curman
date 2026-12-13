"""Scheduled reminders: upcoming deadlines and overdue work. Safe to run repeatedly (every
notification has a dedupe key per record and day/deadline), so a cron job can run it daily or
more often without duplicating messages."""

from datetime import date, timedelta
from typing import Any

from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.evidence.models import EvidenceRequest, RequestStatus
from apps.governance.models import Commitment, CommitmentStatus
from apps.identity.models import User
from apps.improvement_plans.models import FINAL_ACTION_STATUSES, ImprovementAction
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors
from apps.quality_processes.models import AssessmentAssignment, ProcessActivity

LEAD_DAYS = 3


def _users(person_id: int | None) -> list[User]:
    if person_id is None:
        return []
    return list(User.objects.filter(pk__in=org_selectors.users_for_person(person_id)))


def _remind(
    *,
    person_id: int | None,
    due: date | None,
    today: date,
    key: str,
    title: Any,
    link: str,
    entity: Any,
) -> int:
    if due is None:
        return 0
    if due < today:
        kind, label, dedupe = "overdue", _("Overdue: %(title)s"), f"{key}:overdue:{due}"
    else:
        kind, label, dedupe = "deadline", _("Due %(date)s: %(title)s"), f"{key}:due:{due}"
    return len(
        notifications.notify(
            recipients=_users(person_id),
            kind=kind,
            title=label % {"title": str(title)[:200], "date": due.isoformat()},
            link=link,
            entity=entity,
            dedupe_key=dedupe,
        )
    )


def send_reminders(today: date | None = None) -> dict[str, int]:
    day = today or timezone.localdate()
    horizon = day + timedelta(days=LEAD_DAYS)
    sent = {
        "activities": 0,
        "evidence_requests": 0,
        "commitments": 0,
        "assessments": 0,
        "actions": 0,
    }
    for a in ProcessActivity.objects.filter(
        status__in=["pending", "in_progress", "blocked"], due_date__lte=horizon
    ).iterator():
        sent["activities"] += _remind(
            person_id=a.responsible_id,
            due=a.due_date,
            today=day,
            key=f"activity:{a.pk}",
            title=a.title,
            link=f"/quality-work?process={a.process_id}&tab=activities",
            entity=a,
        )
    for r in EvidenceRequest.objects.filter(
        status__in=[RequestStatus.OPEN, RequestStatus.CORRECTION_REQUESTED],
        due_date__lte=horizon,
    ).iterator():
        sent["evidence_requests"] += _remind(
            person_id=r.requested_from_id,
            due=r.due_date,
            today=day,
            key=f"evidence-request:{r.pk}",
            title=r.title,
            link=f"/evidence-requests?request={r.pk}",
            entity=r,
        )
    for c in Commitment.objects.filter(
        status__in=[CommitmentStatus.OPEN, CommitmentStatus.IN_PROGRESS], due_date__lte=horizon
    ).iterator():
        sent["commitments"] += _remind(
            person_id=c.responsible_id,
            due=c.due_date,
            today=day,
            key=f"commitment:{c.pk}",
            title=c.description,
            link=f"/governance?meeting={c.meeting_id}",
            entity=c,
        )
    for asg in (
        AssessmentAssignment.objects.filter(is_active=True, due_date__lte=horizon)
        .select_related("process")
        .iterator()
    ):
        sent["assessments"] += _remind(
            person_id=asg.assessor_id,
            due=asg.due_date,
            today=day,
            key=f"assessment-assignment:{asg.pk}",
            title=asg.process.name,
            link=f"/quality-work?process={asg.process_id}&tab=assessments",
            entity=asg,
        )
    for act in (
        ImprovementAction.objects.filter(deadline__lte=horizon)
        .exclude(status__in=FINAL_ACTION_STATUSES)
        .iterator()
    ):
        sent["actions"] += _remind(
            person_id=act.responsible_person_id,
            due=act.deadline,
            today=day,
            key=f"improvement-action:{act.pk}",
            title=act.description,
            link=f"/improvement-plans?plan={act.plan_id}",
            entity=act,
        )
    return sent
