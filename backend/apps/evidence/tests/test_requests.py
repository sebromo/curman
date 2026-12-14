"""Evidence requests: request → response → correction → new version → acceptance, with history,
addressee access and scope checks. Also evidence reuse rules."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.evidence import request_services as rs
from apps.evidence import services
from apps.evidence.models import EvidenceItem, EvidenceRequestEvent, RequestStatus
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit, Person
from common.testing import link_account

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n" + b"x" * 100 + b"\n%%EOF\n"
COORD = [
    "evidence.view_evidencerequest",
    "evidence.add_evidencerequest",
    "evidence.change_evidencerequest",
    "evidence.review_evidencerequest",
    "evidence.view_evidenceitem",
]
CONTRIBUTOR = [
    "evidence.view_evidenceitem",
    "evidence.add_evidenceitem",
    "evidence.add_evidenceversion",
    "evidence.view_evidencerequest",
]


@pytest.fixture
def ctx(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> dict[str, Any]:
    coord = make_user("coord")
    grant(coord, COORD, faculty)
    contributor = make_user("contrib")
    grant(contributor, CONTRIBUTOR, faculty)
    person = Person.objects.create(person_type="staff", first_name="Luis", last_name="R")
    link_account(person, contributor)
    item = EvidenceItem.objects.create(name="Actas", responsible_unit=faculty, created_by=coord)
    request = rs.create_request(
        data={
            "title": "Actas del comité 2025",
            "responsible_unit": faculty,
            "requested_from": person,
            "due_date": datetime.date.today() + datetime.timedelta(days=5),
        },
        actor=coord,
    )
    return {"coord": coord, "contrib": contributor, "item": item, "req": request, "unit": faculty}


def _upload(ctx: dict[str, Any], content: bytes = PDF) -> Any:
    return services.add_version(
        item_id=ctx["item"].pk,
        upload=SimpleUploadedFile("a.pdf", content),
        notes="",
        actor=ctx["contrib"],
    )


def test_full_cycle_with_correction_preserves_history(ctx: dict[str, Any]) -> None:
    v1 = _upload(ctx)
    rs.submit_response(request_id=ctx["req"].pk, version_id=v1.pk, actor=ctx["contrib"])
    with pytest.raises(ValidationError):  # a correction request needs a reason
        rs.review_response(request_id=ctx["req"].pk, decision="correct", actor=ctx["coord"])
    rs.review_response(
        request_id=ctx["req"].pk, decision="correct", notes="Falta firma", actor=ctx["coord"]
    )
    with pytest.raises(ValidationError):  # the same version cannot be resubmitted
        rs.submit_response(request_id=ctx["req"].pk, version_id=v1.pk, actor=ctx["contrib"])
    v2 = _upload(ctx, PDF + b"signed")
    rs.submit_response(request_id=ctx["req"].pk, version_id=v2.pk, actor=ctx["contrib"])
    done = rs.review_response(request_id=ctx["req"].pk, decision="accept", actor=ctx["coord"])
    assert done.status == RequestStatus.ACCEPTED and done.response_version == v2
    actions = list(
        EvidenceRequestEvent.objects.filter(request=done).values_list("action", flat=True)
    )
    assert actions == ["created", "submitted", "correction_requested", "submitted", "accepted"]
    assert ctx["item"].versions.count() == 2


def test_addressee_cannot_review_and_strangers_cannot_respond(
    ctx: dict[str, Any], make_user: Callable[..., User]
) -> None:
    v1 = _upload(ctx)
    stranger = make_user("stranger")
    with pytest.raises(PermissionDenied):
        rs.submit_response(request_id=ctx["req"].pk, version_id=v1.pk, actor=stranger)
    rs.submit_response(request_id=ctx["req"].pk, version_id=v1.pk, actor=ctx["contrib"])
    with pytest.raises(PermissionDenied):
        rs.review_response(request_id=ctx["req"].pk, decision="accept", actor=ctx["contrib"])


def test_overdue_listing(ctx: dict[str, Any]) -> None:
    type(ctx["req"]).objects.filter(pk=ctx["req"].pk).update(
        due_date=datetime.date.today() - datetime.timedelta(days=1)
    )
    assert list(rs.overdue()) == [ctx["req"]]


def test_api_addressee_sees_own_requests_only(
    ctx: dict[str, Any],
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    other_faculty: OrganizationalUnit,
    client_for: Callable[[User | None], APIClient],
) -> None:
    contrib = client_for(ctx["contrib"])
    rows = contrib.get("/api/v1/evidence/requests/?mine=true").json()["results"]
    assert [r["id"] for r in rows] == [ctx["req"].pk]
    v1 = _upload(ctx)
    res = contrib.post(
        f"/api/v1/evidence/requests/{ctx['req'].pk}/respond/", {"version": v1.pk}, format="json"
    )
    assert res.status_code == 200 and res.json()["status"] == "submitted"
    review = contrib.post(
        f"/api/v1/evidence/requests/{ctx['req'].pk}/review/", {"decision": "accept"}, format="json"
    )
    assert review.status_code == 403
    outsider = make_user("outsider")
    grant(outsider, COORD, other_faculty)
    other = client_for(outsider)
    assert other.get("/api/v1/evidence/requests/").json()["count"] == 0
    assert other.get(f"/api/v1/evidence/requests/{ctx['req'].pk}/").status_code == 404


def test_expired_evidence_needs_reuse_justification(ctx: dict[str, Any], admin: User) -> None:
    v1 = _upload(ctx)
    EvidenceItem.objects.filter(pk=ctx["item"].pk).update(
        valid_until=datetime.date.today() - datetime.timedelta(days=1)
    )
    kwargs = {
        "version_id": v1.pk,
        "target_type": "organization.organizationalunit",
        "target_id": ctx["unit"].pk,
        "purpose": "Reuso",
        "actor": admin,
    }
    with pytest.raises(ValidationError):
        services.link_evidence(**kwargs)
    link = services.link_evidence(**kwargs, reuse_justification="El acta sigue vigente")
    assert link.reuse_justification == "El acta sigue vigente"


def test_rejected_version_cannot_be_linked(ctx: dict[str, Any], admin: User) -> None:
    v1 = _upload(ctx)
    services.verify_version(version_id=v1.pk, approve=False, notes="Ilegible", actor=admin)
    with pytest.raises(ValidationError):
        services.link_evidence(
            version_id=v1.pk,
            target_type="organization.organizationalunit",
            target_id=ctx["unit"].pk,
            purpose="",
            actor=admin,
        )


@pytest.mark.spanish_catalog
def test_addressee_and_requester_are_notified(ctx: dict[str, Any]) -> None:
    """Titles are rendered in each recipient's language (Spanish by default)."""
    from apps.notifications.models import Notification

    def titles(user: User) -> list[str]:
        return list(
            Notification.objects.filter(recipient=user)
            .order_by("id")
            .values_list("title", flat=True)
        )

    assert titles(ctx["contrib"]) == ["Evidencia solicitada: Actas del comité 2025"]
    v1 = _upload(ctx)
    rs.submit_response(request_id=ctx["req"].pk, version_id=v1.pk, actor=ctx["contrib"])
    assert titles(ctx["coord"]) == ["Evidencia entregada: Actas del comité 2025"]
    rs.review_response(
        request_id=ctx["req"].pk, decision="correct", notes="Falta firma", actor=ctx["coord"]
    )
    assert titles(ctx["contrib"])[-1] == "Corrección solicitada: Actas del comité 2025"
    link = Notification.objects.filter(recipient=ctx["contrib"]).latest("id").link
    assert link == f"/evidence-requests?request={ctx['req'].pk}"


def test_superuser_without_person_has_no_requests_addressed(admin: User) -> None:
    # Requests are addressed to people; only a superuser may have no person.
    assert not rs.addressed_to(admin).exists()
