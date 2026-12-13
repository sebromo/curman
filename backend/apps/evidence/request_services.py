"""Evidence requests: request → response (an exact evidence version) → review (accept, ask for a
correction, reject). A correction is answered with a new version; earlier versions and every
step stay in the history."""

from datetime import date
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.access_control.services import has_permission, require
from apps.audit import services as audit
from apps.identity.models import User
from apps.notifications import services as notifications
from apps.organization import selectors as org_selectors

from .models import (
    OPEN_REQUEST_STATUSES,
    EvidenceRequest,
    EvidenceRequestEvent,
    EvidenceVersion,
    RequestStatus,
)
from .services import can_access_version, resolve_target

PERM_ADD = "evidence.add_evidencerequest"
PERM_CHANGE = "evidence.change_evidencerequest"
PERM_REVIEW = "evidence.review_evidencerequest"
Action = EvidenceRequestEvent.Action


def _event(
    request: EvidenceRequest,
    action: str,
    actor: User,
    notes: str = "",
    version: EvidenceVersion | None = None,
) -> None:
    EvidenceRequestEvent.objects.create(
        request=request, action=action, notes=notes, version=version, actor=actor
    )
    audit.record(
        actor=actor,
        action=f"evidence.request_{action}",
        entity=request,
        changes={"status": request.status, "version": version.pk if version else None},
        context=notes[:200],
    )
    _notify(request, action, actor)


_ADDRESSEE_TITLES: dict[str, Any] = {
    Action.CREATED: gettext_lazy("Evidence requested: %(title)s"),
    Action.REASSIGNED: gettext_lazy("Evidence requested: %(title)s"),
    Action.CORRECTION_REQUESTED: gettext_lazy("Correction requested: %(title)s"),
    Action.ACCEPTED: gettext_lazy("Evidence accepted: %(title)s"),
    Action.REJECTED: gettext_lazy("Evidence rejected: %(title)s"),
    Action.CANCELLED: gettext_lazy("Evidence request cancelled: %(title)s"),
}


def _notify(request: EvidenceRequest, action: str, actor: User) -> None:
    """Tells the addressee about requests and decisions, and the requester about responses.
    Nobody is notified of their own action."""
    if action == Action.SUBMITTED:
        recipients = [request.requested_by]
        title = gettext_lazy("Evidence submitted: %(title)s")
    elif action in _ADDRESSEE_TITLES and request.requested_from_id is not None:
        user_ids = org_selectors.users_for_person(request.requested_from_id)
        recipients = list(User.objects.filter(pk__in=user_ids))
        title = _ADDRESSEE_TITLES[action]
    else:
        return
    notifications.notify(
        recipients=[u for u in recipients if u.pk != actor.pk],
        kind="evidence_request",
        title=title % {"title": request.title},
        body=f"{request.due_date:%Y-%m-%d}" if request.due_date else "",
        link=f"/evidence-requests?request={request.pk}",
        entity=request,
    )


@transaction.atomic
def create_request(
    *,
    data: dict[str, Any],
    actor: User,
    target_type: str = "",
    target_id: int | None = None,
) -> EvidenceRequest:
    unit = data["responsible_unit"]
    require(actor, PERM_ADD, unit)
    request = EvidenceRequest(requested_by=actor, **data)
    if target_type:
        if target_id is None:
            raise ValidationError({"target_id": _("Choose the record the evidence is for.")})
        content_type, target = resolve_target(target_type, target_id)
        request.target_type = content_type
        request.target_id = target.pk
    if request.due_date is not None and request.due_date < timezone.localdate():
        raise ValidationError({"due_date": _("The due date is in the past.")})
    request.full_clean()
    request.save()
    _event(request, Action.CREATED, actor, request.justification)
    return request


def _lock(request_id: int) -> EvidenceRequest:
    return (
        EvidenceRequest.objects.select_for_update(of=("self",))
        .select_related("responsible_unit")
        .get(pk=request_id)
    )


def is_addressee(request: EvidenceRequest, actor: User) -> bool:
    person = org_selectors.person_for_user(actor)
    return person is not None and request.requested_from_id == person.pk


@transaction.atomic
def submit_response(
    *, request_id: int, version_id: int, actor: User, notes: str = ""
) -> EvidenceRequest:
    """The addressee (or anyone who may manage requests in the unit) answers with a version."""
    request = _lock(request_id)
    if not (
        is_addressee(request, actor) or has_permission(actor, PERM_CHANGE, request.responsible_unit)
    ):
        raise PermissionDenied
    if request.status not in (RequestStatus.OPEN, RequestStatus.CORRECTION_REQUESTED):
        raise ValidationError(_("The request is not waiting for a response."))
    version = EvidenceVersion.objects.select_related("item__responsible_unit").get(pk=version_id)
    if not can_access_version(actor, version):
        raise PermissionDenied
    if request.response_version_id == version.pk:
        raise ValidationError({"version": _("Upload a new version with the corrections.")})
    request.response_version = version
    request.status = RequestStatus.SUBMITTED
    request.save()
    _event(request, Action.SUBMITTED, actor, notes.strip(), version)
    return request


@transaction.atomic
def review_response(
    *, request_id: int, decision: str, actor: User, notes: str = ""
) -> EvidenceRequest:
    request = _lock(request_id)
    require(actor, PERM_REVIEW, request.responsible_unit)
    if request.status != RequestStatus.SUBMITTED:
        raise ValidationError(_("Only submitted responses can be reviewed."))
    targets = {
        "accept": RequestStatus.ACCEPTED,
        "correct": RequestStatus.CORRECTION_REQUESTED,
        "reject": RequestStatus.REJECTED,
    }
    if decision not in targets:
        raise ValidationError({"decision": _("Choose accept, correct or reject.")})
    if decision != "accept" and not notes.strip():
        raise ValidationError({"notes": _("Explain what is wrong or missing.")})
    if is_addressee(request, actor):
        raise PermissionDenied(_("You cannot review your own response."))
    request.status = targets[decision]
    if request.status in (RequestStatus.ACCEPTED, RequestStatus.REJECTED):
        request.closed_at = timezone.now()
    request.save()
    _event(request, request.status, actor, notes.strip(), request.response_version)
    return request


@transaction.atomic
def cancel_request(*, request_id: int, reason: str, actor: User) -> EvidenceRequest:
    request = _lock(request_id)
    require(actor, PERM_CHANGE, request.responsible_unit)
    if request.status not in OPEN_REQUEST_STATUSES:
        raise ValidationError(_("The request is already closed."))
    if not reason.strip():
        raise ValidationError({"reason": _("Explain why.")})
    request.status = RequestStatus.CANCELLED
    request.closed_at = timezone.now()
    request.save()
    _event(request, Action.CANCELLED, actor, reason.strip())
    return request


@transaction.atomic
def reassign_request(
    *, request_id: int, person_id: int, actor: User, due_date: date | None = None, notes: str = ""
) -> EvidenceRequest:
    request = _lock(request_id)
    require(actor, PERM_CHANGE, request.responsible_unit)
    if request.status not in OPEN_REQUEST_STATUSES:
        raise ValidationError(_("The request is already closed."))
    request.requested_from_id = person_id
    if due_date is not None:
        request.due_date = due_date
    request.save()
    _event(request, Action.REASSIGNED, actor, notes.strip())
    return request


def addressed_to(user: User) -> QuerySet[EvidenceRequest]:
    person = org_selectors.person_for_user(user)
    if person is None:
        return EvidenceRequest.objects.none()
    return EvidenceRequest.objects.filter(requested_from=person)


def overdue(qs: QuerySet[EvidenceRequest] | None = None) -> QuerySet[EvidenceRequest]:
    base = qs if qs is not None else EvidenceRequest.objects.all()
    return base.filter(status__in=OPEN_REQUEST_STATUSES, due_date__lt=timezone.localdate()).filter(
        ~Q(status=RequestStatus.SUBMITTED)
    )
