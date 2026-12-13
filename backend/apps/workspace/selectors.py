"""The personal work queue: what the user must do, what is overdue, what waits for their review
or approval. Every item points to the record where the work is done. Read-only; no model."""

from datetime import timedelta
from typing import Any

from django.utils import timezone

from apps.access_control.services import has_permission, scope_q
from apps.evidence import request_services
from apps.evidence.models import OPEN_REQUEST_STATUSES, EvidenceRequest, RequestStatus
from apps.governance import services as governance
from apps.governance.models import CommitmentStatus, Meeting, MinutesStatus
from apps.identity.models import User
from apps.improvement_plans.models import FINAL_ACTION_STATUSES, ImprovementAction
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors
from apps.quality_processes import activity_services
from apps.quality_processes.models import (
    AcademicJudgment,
    ActivityStatus,
    AssessmentAssignment,
    AssessmentStatus,
    Deliberation,
    IndividualAssessment,
    JudgmentStatus,
    Participant,
    ProcessActivity,
)

HORIZON_DAYS = 14


def _scoped(qs: Any, user: User, perm: str, lookup: str) -> Any:
    q = scope_q(user, perm, lookup)
    if q is None:
        return qs if has_permission(user, perm) else qs.none()
    return qs.filter(q)


def _item(
    kind: str,
    title: str,
    link: str,
    *,
    due: Any = None,
    status: str = "",
    detail: str = "",
    entity_id: int | None = None,
) -> dict[str, Any]:
    today = timezone.localdate()
    return {
        "kind": kind,
        "id": entity_id,
        "title": title[:300],
        "detail": detail[:300],
        "status": status,
        "due_date": due.isoformat() if due else None,
        "overdue": bool(due and due < today),
        "link": link,
    }


def work_items(user: User) -> dict[str, Any]:
    today = timezone.localdate()
    person = org_selectors.person_for_user(user)
    todo: list[dict[str, Any]] = []
    review: list[dict[str, Any]] = []

    for a in activity_services.open_activities(activity_services.assigned_to(user)).select_related(
        "process"
    )[:100]:
        todo.append(
            _item(
                "activity",
                a.title,
                f"/quality-work?process={a.process_id}&tab=activities",
                due=a.due_date,
                status=a.status,
                detail=a.process.name,
                entity_id=a.pk,
            )
        )

    if person is not None:
        assigned = AssessmentAssignment.objects.filter(
            assessor=person, is_active=True
        ).select_related("process", "requirement")
        for asg in assigned[:100]:
            done = IndividualAssessment.objects.filter(
                process=asg.process, assessor=user, status=AssessmentStatus.SUBMITTED
            )
            if asg.requirement_id:
                done = done.filter(requirement_id=asg.requirement_id)
            if not done.exists():
                label = asg.requirement.code if asg.requirement is not None else asg.process.name
                todo.append(
                    _item(
                        "assessment",
                        label,
                        f"/quality-work?process={asg.process_id}&tab=assessments",
                        due=asg.due_date,
                        detail=asg.process.name,
                        entity_id=asg.pk,
                    )
                )
        for item in IndividualAssessment.objects.filter(
            assessor=user, status=AssessmentStatus.REVISION_REQUESTED
        ).select_related("process", "requirement"):
            todo.append(
                _item(
                    "assessment_revision",
                    item.requirement.code,
                    f"/quality-work?process={item.process_id}&tab=assessments",
                    status=item.status,
                    detail=item.review_notes,
                    entity_id=item.pk,
                )
            )
        processes = Participant.objects.filter(person=person).values("process_id")
        for d in Deliberation.objects.filter(
            status="open", process_id__in=processes
        ).select_related("requirement", "process")[:100]:
            if d.committee_id and not org_selectors.is_active_committee_member(
                person.pk, d.committee_id
            ):
                continue
            todo.append(
                _item(
                    "deliberation",
                    f"{d.requirement.code} {d.requirement.name}",
                    f"/quality-work?process={d.process_id}&tab=deliberations",
                    detail=d.process.name,
                    entity_id=d.pk,
                )
            )

    for r in request_services.addressed_to(user).filter(
        status__in=[RequestStatus.OPEN, RequestStatus.CORRECTION_REQUESTED]
    )[:100]:
        todo.append(
            _item(
                "evidence_request",
                r.title,
                f"/evidence-requests?request={r.pk}",
                due=r.due_date,
                status=r.status,
                entity_id=r.pk,
            )
        )

    for c in (
        governance.commitments_for(user)
        .filter(status__in=[CommitmentStatus.OPEN, CommitmentStatus.IN_PROGRESS])
        .select_related("meeting")[:100]
    ):
        todo.append(
            _item(
                "commitment",
                c.description,
                f"/governance?meeting={c.meeting_id}",
                due=c.due_date,
                status=c.status,
                detail=c.meeting.title,
                entity_id=c.pk,
            )
        )

    if person is not None:
        for act in (
            ImprovementAction.objects.filter(responsible_person=person)
            .exclude(status__in=FINAL_ACTION_STATUSES)
            .select_related("plan")[:100]
        ):
            todo.append(
                _item(
                    "improvement_action",
                    act.description,
                    f"/improvement-plans?plan={act.plan_id}",
                    due=act.deadline,
                    status=act.status,
                    detail=act.plan.title,
                    entity_id=act.pk,
                )
            )

    # Work waiting for the user's review or approval, within their scope.
    for j in _scoped(
        AcademicJudgment.objects.filter(status=JudgmentStatus.IN_REVIEW),
        user,
        "quality_processes.approve_academicjudgment",
        "process__responsible_unit__path",
    ).select_related("requirement", "process")[:100]:
        review.append(
            _item(
                "judgment_approval",
                f"{j.requirement.code} v{j.version}",
                f"/quality-work?process={j.process_id}&tab=judgments",
                detail=j.process.name,
                entity_id=j.pk,
            )
        )
    for r in _scoped(
        EvidenceRequest.objects.filter(status=RequestStatus.SUBMITTED),
        user,
        request_services.PERM_REVIEW,
        "responsible_unit__path",
    ).exclude(requested_from=person)[:100]:
        review.append(
            _item("evidence_review", r.title, f"/evidence-requests?request={r.pk}", entity_id=r.pk)
        )
    for a in _scoped(
        ProcessActivity.objects.filter(status=ActivityStatus.AWAITING_REVIEW),
        user,
        activity_services.PERM_CHANGE,
        "process__responsible_unit__path",
    ).select_related("process")[:100]:
        review.append(
            _item(
                "deliverable_review",
                a.title,
                f"/quality-work?process={a.process_id}&tab=activities",
                detail=a.process.name,
                entity_id=a.pk,
            )
        )
    for m in _scoped(
        Meeting.objects.filter(minutes_status=MinutesStatus.DRAFT),
        user,
        "governance.approve_minutes",
        "committee__responsible_unit__path",
    )[:100]:
        review.append(
            _item("minutes_approval", m.title, f"/governance?meeting={m.pk}", entity_id=m.pk)
        )

    horizon = today + timedelta(days=HORIZON_DAYS)
    upcoming = sorted(
        (
            i
            for i in todo
            if i["due_date"] and today.isoformat() <= i["due_date"] <= horizon.isoformat()
        ),
        key=lambda i: i["due_date"],
    )
    overdue = [i for i in todo if i["overdue"]]
    open_requests_in_scope = _scoped(
        EvidenceRequest.objects.filter(status__in=OPEN_REQUEST_STATUSES),
        user,
        "evidence.view_evidencerequest",
        "responsible_unit__path",
    )
    return {
        "linked_person": person is not None,
        "counts": {
            "todo": len(todo),
            "overdue": len(overdue),
            "awaiting_my_review": len(review),
            "upcoming": len(upcoming),
            "unread_notifications": notifications.unread_count(user),
            "open_evidence_requests_in_scope": open_requests_in_scope.count(),
        },
        "todo": sorted(todo, key=lambda i: (i["due_date"] is None, i["due_date"] or "")),
        "awaiting_review": review,
        "upcoming": upcoming,
        "overdue": overdue,
    }
