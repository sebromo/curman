"""Cross-module end-to-end journeys through the HTTP API, with real session login and CSRF
enforcement (as the browser client uses it). Numbers refer to the mandatory scenarios listed in
docs/E2E-SCENARIOS.md."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from conftest import PASSWORD
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.evidence.models import EvidenceItem
from apps.governance.models import Meeting
from apps.identity.models import User
from apps.indicators.tests.test_indicators import published_definition
from apps.master_tables.tests.test_master_tables import _format
from apps.organization.models import Committee, OrganizationalUnit, Person, UserPersonLink
from apps.surveys.models import Survey

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n" + b"x" * 100 + b"\n%%EOF\n"


@pytest.fixture(autouse=True)
def _clear_throttles() -> None:
    cache.clear()


def browser_session(username: str) -> APIClient:
    """Logs in like the SPA: fetch the CSRF cookie, log in, then send X-CSRFToken on writes."""
    client = APIClient(enforce_csrf_checks=True)
    assert client.get("/api/v1/auth/session/").status_code == 200
    token = client.cookies["csrftoken"].value
    res = client.post(
        "/api/v1/auth/login/",
        {"username": username, "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert res.status_code == 200, res.content
    client.credentials(HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    return client


def test_writes_without_csrf_token_are_refused(make_user: Callable[..., User]) -> None:
    make_user("ana")
    client = browser_session("ana")
    client.credentials()  # drop the header
    res = client.post("/api/v1/notifications/mark-read/", {}, format="json")
    assert res.status_code == 403


def test_scenario_5_evidence_request_with_correction(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> None:
    coord = make_user("coord")
    grant(
        coord,
        [
            "evidence.view_evidencerequest",
            "evidence.add_evidencerequest",
            "evidence.change_evidencerequest",
            "evidence.review_evidencerequest",
            "evidence.view_evidenceitem",
        ],
        faculty,
    )
    contrib = make_user("contrib")
    grant(
        contrib,
        [
            "evidence.view_evidenceitem",
            "evidence.add_evidenceitem",
            "evidence.add_evidenceversion",
            "evidence.view_evidencerequest",
        ],
        faculty,
    )
    person = Person.objects.create(person_type="staff", first_name="Luis", last_name="R")
    UserPersonLink.objects.create(user=contrib, person=person, linked_by=coord)
    item = EvidenceItem.objects.create(name="Actas", responsible_unit=faculty, created_by=coord)

    c = browser_session("coord")
    res = c.post(
        "/api/v1/evidence/requests/",
        {
            "title": "Actas 2025",
            "responsible_unit": faculty.pk,
            "requested_from": person.pk,
            "due_date": str(timezone.localdate() + datetime.timedelta(days=7)),
        },
        format="json",
    )
    assert res.status_code == 201, res.content
    req = res.json()["id"]

    u = browser_session("contrib")
    work = u.get("/api/v1/workspace/my-work/").json()
    assert work["linked_person"] is True
    assert u.get("/api/v1/notifications/unread-count/").json()["count"] == 1

    def upload(content: bytes) -> int:
        r = u.post(
            f"/api/v1/evidence/items/{item.pk}/upload/",
            {"file": SimpleUploadedFile("actas.pdf", content), "notes": ""},
            format="multipart",
        )
        assert r.status_code == 201, r.content
        return int(r.json()["id"])

    v1 = upload(PDF)
    assert (
        u.post(
            f"/api/v1/evidence/requests/{req}/respond/", {"version": v1}, format="json"
        ).status_code
        == 200
    )
    bad = c.post(f"/api/v1/evidence/requests/{req}/review/", {"decision": "correct"}, format="json")
    assert bad.status_code == 400  # a correction needs a reason
    r = c.post(
        f"/api/v1/evidence/requests/{req}/review/",
        {"decision": "correct", "notes": "Sin firma"},
        format="json",
    )
    assert r.json()["status"] == "correction_requested"
    v2 = upload(PDF + b"firmado")
    assert (
        u.post(
            f"/api/v1/evidence/requests/{req}/respond/", {"version": v2}, format="json"
        ).status_code
        == 200
    )
    assert (
        u.post(
            f"/api/v1/evidence/requests/{req}/review/", {"decision": "accept"}, format="json"
        ).status_code
        == 403
    )
    done = c.post(
        f"/api/v1/evidence/requests/{req}/review/", {"decision": "accept"}, format="json"
    ).json()
    assert done["status"] == "accepted"
    events = c.get(f"/api/v1/evidence/requests/{req}/events/").json()
    actions = [e["action"] for e in events]
    assert actions == ["created", "submitted", "correction_requested", "submitted", "accepted"]
    assert item.versions.count() == 2  # the first version is preserved


def test_scenario_13_other_scope_sees_nothing(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
    other_faculty: OrganizationalUnit,
) -> None:
    owner = make_user("owner", is_superuser=True)
    published_definition(faculty, owner)
    _format(faculty, owner)
    Survey.objects.create(
        code="sat", title="Satisfacción", responsible_unit=faculty, created_by=owner
    )
    committee = Committee.objects.create(
        name="Comité", committee_type="self_evaluation", responsible_unit=faculty
    )
    Meeting.objects.create(
        committee=committee, title="Sesión 1", scheduled_start=timezone.now(), created_by=owner
    )
    EvidenceItem.objects.create(name="Actas", responsible_unit=faculty, created_by=owner)

    outsider = make_user("outsider")
    perms = [
        f"{app}.view_{model}"
        for app, model in (
            ("indicators", "indicatordefinition"),
            ("master_tables", "mastertabledefinition"),
            ("surveys", "survey"),
            ("governance", "meeting"),
            ("evidence", "evidenceitem"),
        )
    ]
    grant(outsider, perms, other_faculty)
    client = browser_session("outsider")
    for path in (
        "/api/v1/indicators/definitions/",
        "/api/v1/master-tables/definitions/",
        "/api/v1/surveys/surveys/",
        "/api/v1/governance/meetings/",
        "/api/v1/evidence/items/",
    ):
        res = client.get(path)
        assert res.status_code == 200, path
        assert res.json()["count"] == 0, path
