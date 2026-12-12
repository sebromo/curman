"""Persisted applicability answers: stored with their basis, never rewritten."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.regulatory_framework.importer import import_dataset
from apps.regulatory_framework.models import (
    ApplicabilityRule,
    PublishedRecordError,
    ResolutionRecord,
)

pytestmark = pytest.mark.django_db

BASELINE = Path(__file__).resolve().parents[1] / "data" / "baseline-co.json"
URL = "/api/v1/regulatory/resolutions/"


@pytest.fixture(autouse=True)
def loaded(admin: User) -> None:
    import_dataset(BASELINE.read_bytes(), file_name="baseline-co.json", actor=admin)


@pytest.fixture
def recorder(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    u = make_user("recorder")
    grant(
        u,
        [
            "regulatory_framework.add_resolutionrecord",
            "regulatory_framework.view_resolutionrecord",
        ],
    )
    return u


def client_for(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c


QUESTION = {
    "process_type": "cna-acreditacion",
    "reference_date": "2027-03-01",
    "as_of": "2027-03-01",
    "subject_kind": "program",
    "include_unvalidated": True,
    "subject_reference": "Tecnología en Desarrollo de Software",
    "purpose": "Planeación de la autoevaluación",
}


def test_record_keeps_answer_and_basis(recorder: User) -> None:
    r = client_for(recorder).post(f"{URL}record/", QUESTION, format="json")
    assert r.status_code == 201, r.json()
    body = r.json()
    assert body["outcome"] == "resolved" and body["provisional"] is True
    assert body["snapshot"]["decisive_rules"][0]["code"] == "cna-acreditacion-program-a01-2025"
    assert body["min_verification"] == "institutionally_validated"
    assert client_for(recorder).get(URL).json()["count"] == 1


def test_record_survives_later_rule_changes(recorder: User) -> None:
    client_for(recorder).post(f"{URL}record/", QUESTION, format="json")
    ApplicabilityRule.objects.filter(code="cna-acreditacion-program-a01-2025").update(
        is_active=False
    )
    record = ResolutionRecord.objects.get()
    assert record.outcome == "resolved"
    assert record.snapshot["decisive_rules"][0]["code"] == "cna-acreditacion-program-a01-2025"


def test_records_are_append_only(recorder: User) -> None:
    client_for(recorder).post(f"{URL}record/", QUESTION, format="json")
    record = ResolutionRecord.objects.get()
    record.purpose = "otra"
    with pytest.raises(PublishedRecordError):
        record.save()
    with pytest.raises(PublishedRecordError):
        record.delete()


def test_recording_requires_permission(
    make_user: Callable[..., User], grant: Callable[..., Any]
) -> None:
    u = make_user("reader")
    grant(u, ["regulatory_framework.view_resolutionrecord"])
    assert client_for(u).post(f"{URL}record/", QUESTION, format="json").status_code == 403


def test_unknown_process_type_is_rejected(recorder: User) -> None:
    r = client_for(recorder).post(
        f"{URL}record/", {**QUESTION, "process_type": "nope"}, format="json"
    )
    assert r.status_code == 400
