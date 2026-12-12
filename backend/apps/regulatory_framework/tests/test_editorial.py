"""Editing regulatory content through the API: permissions, re-validation and immutability."""

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.identity.models import User
from apps.regulatory_framework import services
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    RegulatoryFramework,
    RegulatoryInstrument,
    VerificationEvent,
    VersionStatus,
)

pytestmark = pytest.mark.django_db
BASE = "/api/v1/regulatory"
EDIT = [
    f"regulatory_framework.{action}_{model}"
    for action in ("view", "add", "change")
    for model in (
        "regulatoryinstrument",
        "regulatoryframework",
        "frameworkversion",
        "frameworknode",
        "applicabilityrule",
        "processtype",
    )
]


@pytest.fixture
def editor(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    u = make_user("editor")
    grant(u, [*EDIT, "regulatory_framework.validate_content"])
    return u


def client_for(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c


def test_editor_creates_instrument_pending(editor: User) -> None:
    r = client_for(editor).post(
        f"{BASE}/instruments/",
        {
            "issuing_authority": "CESU",
            "document_type": "agreement",
            "number": "09",
            "year": 2030,
            "official_name": "Acuerdo de prueba",
            "verification_status": "officially_verified",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    assert r.json()["verification_status"] == "pending_validation"
    assert AuditRecord.objects.filter(entity_type="regulatory_framework.regulatoryinstrument")


def test_editing_validated_content_resets_it_to_pending(
    editor: User, instrument: RegulatoryInstrument
) -> None:
    services.set_verification_status(
        target="instrument",
        target_id=instrument.pk,
        to_status="institutionally_validated",
        notes="Revisado",
        actor=editor,
    )
    r = client_for(editor).patch(
        f"{BASE}/instruments/{instrument.pk}/", {"summary": "Nuevo resumen"}, format="json"
    )
    assert r.status_code == 200
    assert r.json()["verification_status"] == "pending_validation"
    event = VerificationEvent.objects.filter(instrument=instrument).first()
    assert event is not None and event.to_status == "pending_validation"


def test_unchanged_patch_keeps_validation(editor: User, instrument: RegulatoryInstrument) -> None:
    services.set_verification_status(
        target="instrument",
        target_id=instrument.pk,
        to_status="institutionally_validated",
        notes="Revisado",
        actor=editor,
    )
    client_for(editor).patch(
        f"{BASE}/instruments/{instrument.pk}/",
        {"official_name": instrument.official_name},
        format="json",
    )
    instrument.refresh_from_db()
    assert instrument.verification_status == "institutionally_validated"


def test_nodes_of_published_versions_cannot_be_edited(
    editor: User, framework: RegulatoryFramework, node_types: list[FrameworkNodeType]
) -> None:
    version = FrameworkVersion.objects.create(framework=framework, label="v1")
    node = FrameworkNode.objects.create(
        version=version, node_type=node_types[0], code="F1", name="Factor"
    )
    FrameworkVersion.objects.filter(pk=version.pk).update(status=VersionStatus.IN_REVIEW)
    r = client_for(editor).patch(f"{BASE}/nodes/{node.pk}/", {"name": "Otro"}, format="json")
    assert r.status_code == 400


def test_editing_requires_permission(
    make_user: Callable[..., User], grant: Callable[..., Any], instrument: RegulatoryInstrument
) -> None:
    u = make_user("viewer")
    grant(u, ["regulatory_framework.view_regulatoryinstrument"])
    r = client_for(u).patch(f"{BASE}/instruments/{instrument.pk}/", {"summary": "x"}, format="json")
    assert r.status_code == 403


def test_status_cannot_be_forced_through_the_api(
    editor: User, framework: RegulatoryFramework
) -> None:
    version = FrameworkVersion.objects.create(framework=framework, label="v1")
    r = client_for(editor).patch(
        f"{BASE}/versions/{version.pk}/", {"status": "published"}, format="json"
    )
    assert r.status_code == 200
    version.refresh_from_db()
    assert version.status == VersionStatus.DRAFT
