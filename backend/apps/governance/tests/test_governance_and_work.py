"""Activities, meetings, commitments, notifications, reminders and the personal work queue."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.evidence import services as evidence_services
from apps.evidence.models import EvidenceItem
from apps.governance import services as gov
from apps.governance.models import Commitment, MeetingDecision
from apps.identity.models import User
from apps.notifications import services as notifications
from apps.notifications.models import Notification
from apps.organization.models import (
    Committee,
    CommitteeMembership,
    OrganizationalUnit,
    Person,
    UserPersonLink,
)
from apps.quality_processes import activity_services as acts
from apps.quality_processes.models import ProcessActivity, ProcessStatus, QualityProcess
from apps.workspace.reminders import send_reminders

pytestmark = pytest.mark.django_db
TODAY = datetime.date.today()
PDF = b"%PDF-1.7\n" + b"x" * 100 + b"\n%%EOF\n"
MANAGER = [
    "quality_processes.view_qualityprocess",
    "quality_processes.view_processactivity",
    "quality_processes.add_processactivity",
    "quality_processes.change_processactivity",
    "governance.view_meeting",
    "governance.add_meeting",
    "governance.change_meeting",
    "governance.approve_minutes",
    "governance.view_commitment",
    "evidence.view_evidenceitem",
    "evidence.add_evidenceversion",
]
WORKER = [
    "quality_processes.view_qualityprocess",
    "evidence.view_evidenceitem",
    "evidence.add_evidenceversion",
    "governance.view_commitment",
    "quality_processes.view_processactivity",
]


@pytest.fixture
def env(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> dict[str, Any]:
    manager = make_user("manager")
    grant(manager, MANAGER, faculty)
    worker = make_user("worker", email="worker@example.org")
    grant(worker, WORKER, faculty)
    person = Person.objects.create(person_type="teacher", first_name="Wen", last_name="W")
    UserPersonLink.objects.create(user=worker, person=person, linked_by=manager)
    process = QualityProcess.objects.create(
        kind="self_evaluation",
        subject_kind="institution",
        responsible_unit=faculty,
        name="Autoevaluación",
        status=ProcessStatus.ACTIVE,
        created_by=manager,
    )
    committee = Committee.objects.create(
        name="Comité curricular", committee_type="curriculum", responsible_unit=faculty
    )
    CommitteeMembership.objects.create(
        committee=committee, person=person, start_date=datetime.date(2020, 1, 1)
    )
    item = EvidenceItem.objects.create(name="Informe", responsible_unit=faculty, created_by=manager)
    return {
        "manager": manager,
        "worker": worker,
        "person": person,
        "process": process,
        "committee": committee,
        "item": item,
        "unit": faculty,
    }


def _activity(env: dict[str, Any], **data: Any) -> ProcessActivity:
    return acts.create_activity(
        process_id=env["process"].pk,
        data={"title": "Tarea", "responsible": env["person"], **data},
        actor=env["manager"],
    )


def test_dependencies_block_progress_and_cycles_are_rejected(env: dict[str, Any]) -> None:
    first = _activity(env, title="Recolectar")
    second = acts.create_activity(
        process_id=env["process"].pk,
        data={"title": "Analizar", "responsible": env["person"]},
        depends_on=[first],
        actor=env["manager"],
    )
    with pytest.raises(ValidationError):
        acts.set_status(activity_id=second.pk, to_status="in_progress", actor=env["worker"])
    with pytest.raises(ValidationError):
        acts.update_activity(
            activity_id=first.pk, data={}, depends_on=[second], actor=env["manager"]
        )
    acts.set_status(activity_id=first.pk, to_status="done", actor=env["worker"])
    moved = acts.set_status(activity_id=second.pk, to_status="in_progress", actor=env["worker"])
    assert moved.status == "in_progress"


def test_deliverable_needs_evidence_and_independent_review(env: dict[str, Any]) -> None:
    activity = _activity(env, kind="deliverable", title="Informe final")
    with pytest.raises(ValidationError):
        acts.set_status(activity_id=activity.pk, to_status="done", actor=env["worker"])
    version = evidence_services.add_version(
        item_id=env["item"].pk,
        upload=SimpleUploadedFile("i.pdf", PDF),
        notes="",
        actor=env["worker"],
    )
    activity = acts.set_status(
        activity_id=activity.pk,
        to_status="done",
        deliverable_version_id=version.pk,
        actor=env["worker"],
    )
    assert activity.status == "awaiting_review"
    with pytest.raises(PermissionDenied):  # the responsible person cannot approve
        acts.set_status(activity_id=activity.pk, to_status="done", actor=env["worker"])
    done = acts.set_status(activity_id=activity.pk, to_status="done", actor=env["manager"])
    assert done.status == "done" and done.reviewed_by == env["manager"]


def test_blocking_needs_reason_and_strangers_cannot_move(
    env: dict[str, Any], make_user: Callable[..., User]
) -> None:
    activity = _activity(env)
    with pytest.raises(ValidationError):
        acts.set_status(activity_id=activity.pk, to_status="blocked", actor=env["worker"])
    with pytest.raises(PermissionDenied):
        acts.set_status(activity_id=activity.pk, to_status="in_progress", actor=make_user("x"))


def _held_meeting(env: dict[str, Any]) -> Any:
    meeting = gov.schedule_meeting(
        data={
            "committee": env["committee"],
            "process": env["process"],
            "title": "Sesión 1",
            "scheduled_start": timezone.now() - datetime.timedelta(hours=2),
        },
        actor=env["manager"],
    )
    return gov.set_meeting_status(meeting_id=meeting.pk, status="held", actor=env["manager"])


def test_meeting_minutes_decisions_commitments_and_follow_up(env: dict[str, Any]) -> None:
    meeting = _held_meeting(env)
    assert Notification.objects.filter(recipient=env["worker"], kind="meeting").count() == 1
    gov.record_attendance(
        meeting_id=meeting.pk,
        rows=[{"person": env["person"].pk, "status": "present"}],
        actor=env["manager"],
    )
    decision = gov.add_decision(
        meeting_id=meeting.pk,
        data={"text": "Aprobar el cronograma"},
        target_type="quality_processes.qualityprocess",
        target_id=env["process"].pk,
        actor=env["manager"],
    )
    commitment = gov.add_commitment(
        meeting_id=meeting.pk,
        data={
            "decision": decision,
            "description": "Enviar el informe",
            "responsible": env["person"],
            "due_date": TODAY + datetime.timedelta(days=7),
        },
        actor=env["manager"],
    )
    with pytest.raises(ValidationError):  # minutes are required before approval
        gov.approve_minutes(meeting_id=meeting.pk, actor=env["manager"])
    gov.save_minutes(meeting_id=meeting.pk, minutes="Se discutió…", actor=env["manager"])
    gov.approve_minutes(meeting_id=meeting.pk, actor=env["manager"])
    with pytest.raises(ValidationError):  # approved minutes are closed
        MeetingDecision.objects.create(meeting=meeting, text="Tarde", created_by=env["manager"])
    converted = gov.commitment_to_activity(commitment_id=commitment.pk, actor=env["manager"])
    assert converted.activity is not None
    assert converted.activity.source_reference == f"governance.commitment:{commitment.pk}"
    with pytest.raises(ValidationError):
        gov.set_commitment_status(commitment_id=commitment.pk, status="done", actor=env["worker"])
    done = gov.set_commitment_status(
        commitment_id=commitment.pk, status="done", notes="Enviado", actor=env["worker"]
    )
    assert done.status == "done"
    assert MeetingDecision.objects.get(pk=decision.pk).target == env["process"]


def test_decision_targets_are_whitelisted(env: dict[str, Any]) -> None:
    meeting = _held_meeting(env)
    with pytest.raises(ValidationError):
        gov.add_decision(
            meeting_id=meeting.pk,
            data={"text": "X"},
            target_type="identity.user",
            target_id=env["worker"].pk,
            actor=env["manager"],
        )


def test_reminders_are_idempotent_and_personal_queue_lists_work(
    env: dict[str, Any], client_for: Callable[[User | None], APIClient]
) -> None:
    _activity(env, title="Vencida", due_date=TODAY - datetime.timedelta(days=1))
    _activity(env, title="Pronto", due_date=TODAY + datetime.timedelta(days=2))
    first = send_reminders()
    again = send_reminders()
    assert first["activities"] == 2 and again["activities"] == 0
    kinds = set(Notification.objects.filter(recipient=env["worker"]).values_list("kind", flat=True))
    assert kinds == {"overdue", "deadline"}
    res = client_for(env["worker"]).get("/api/v1/workspace/my-work/")
    assert res.status_code == 200
    body = res.json()
    assert body["counts"]["overdue"] == 1 and body["counts"]["todo"] == 2
    assert all(item["link"].startswith("/quality-work?process=") for item in body["todo"])


def test_email_delivery_retries_then_fails(
    env: dict[str, Any], settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.EMAIL_HOST_CONFIGURED = True
    notifications.set_preference(user=env["worker"], kind="deadline", in_app=True, email=True)
    notifications.notify(recipients=[env["worker"]], kind="deadline", title="Hola", dedupe_key="k")

    def boom(**kwargs: Any) -> None:
        raise ConnectionError

    monkeypatch.setattr("apps.notifications.services.send_mail", boom)
    for _i in range(3):
        notifications.deliver_pending_emails()
    row = Notification.objects.get(recipient=env["worker"])
    assert row.email_status == "failed" and row.email_attempts == 3
    assert row.email_error == "ConnectionError"


def test_notifications_api_only_shows_own(
    env: dict[str, Any], client_for: Callable[[User | None], APIClient]
) -> None:
    notifications.notify(recipients=[env["worker"]], kind="assignment", title="Para worker")
    notifications.notify(recipients=[env["manager"]], kind="assignment", title="Para manager")
    client = client_for(env["worker"])
    rows = client.get("/api/v1/notifications/").json()["results"]
    assert [r["title"] for r in rows] == ["Para worker"]
    assert client.get("/api/v1/notifications/unread-count/").json() == {"count": 1}
    client.post("/api/v1/notifications/mark-read/", {}, format="json")
    assert client.get("/api/v1/notifications/unread-count/").json() == {"count": 0}


def test_api_commitment_visible_to_responsible_only(
    env: dict[str, Any],
    make_user: Callable[..., User],
    client_for: Callable[[User | None], APIClient],
) -> None:
    meeting = _held_meeting(env)
    gov.add_commitment(
        meeting_id=meeting.pk,
        data={"description": "X", "responsible": env["person"], "due_date": TODAY},
        actor=env["manager"],
    )
    rows = client_for(env["worker"]).get("/api/v1/governance/commitments/?mine=true").json()
    assert rows["count"] == 1
    assert client_for(make_user("nobody")).get("/api/v1/governance/meetings/").status_code == 403


def test_send_reminders_command_runs(env: dict[str, Any]) -> None:
    _activity(env, due_date=TODAY)
    call_command("send_reminders", "--no-email", verbosity=0)
    assert Commitment.objects.count() == 0
    assert Notification.objects.filter(kind="deadline").count() == 1
