import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.regulatory_framework.importer import import_dataset
from apps.regulatory_framework.models import (
    FrameworkVersion,
    RegulatoryInstrument,
    VerificationEvent,
)
from apps.regulatory_framework.tests.helpers import establish_source

pytestmark = pytest.mark.django_db

BASELINE = Path(__file__).resolve().parents[1] / "data" / "baseline-co.json"
BASE = "/api/v1/regulatory"


@pytest.fixture
def loaded(admin: User) -> None:
    import_dataset(BASELINE.read_bytes(), file_name="baseline-co.json", actor=admin)


@pytest.fixture
def viewer(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("viewer")
    grant(
        user,
        [
            f"regulatory_framework.view_{m}"
            for m in (
                "regulatoryinstrument",
                "regulatoryframework",
                "frameworkversion",
                "frameworknode",
                "processtype",
                "applicabilityrule",
                "importbatch",
                "verificationevent",
            )
        ],
    )
    return user


@pytest.fixture
def validator(viewer: User, grant: Callable[..., Any]) -> User:
    grant(
        viewer,
        [
            "regulatory_framework.validate_content",
            "regulatory_framework.change_frameworkversion",
            "regulatory_framework.publish_frameworkversion",
        ],
    )
    return viewer


def test_anonymous_and_unprivileged_users_are_refused(
    loaded: None, client_for: Callable[[User | None], APIClient], make_user: Callable[..., User]
) -> None:
    for path in ("instruments/", "versions/", "rules/", "imports/"):
        assert client_for(None).get(f"{BASE}/{path}").status_code in (401, 403)
        assert client_for(make_user(f"u-{path[:3]}")).get(f"{BASE}/{path}").status_code == 403


def test_viewer_reads_provenance(
    loaded: None, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(viewer)
    response = client.get(f"{BASE}/instruments/", {"search": "1330"})
    assert response.status_code == 200
    item = response.json()["results"][0]
    assert item["verification_status"] == "pending_validation"
    assert item["sources"] and item["provenance_notes"]
    assert client.get(f"{BASE}/imports/").json()["count"] == 1

    version = FrameworkVersion.objects.get(framework__code="cna-programas", label="acuerdo-01-2025")
    detail = client.get(f"{BASE}/versions/{version.pk}/").json()
    assert detail["node_count"] == detail["pending_node_count"] == 63
    tree = client.get(f"{BASE}/versions/{version.pk}/tree/").json()
    assert [n["code"] for n in tree][:4] == ["F1", "C1", "C2", "F2"]  # depth-first


def test_viewer_cannot_validate_or_publish(
    loaded: None, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(viewer)
    instrument = RegulatoryInstrument.objects.first()
    assert instrument is not None
    response = client.post(
        f"{BASE}/instruments/{instrument.pk}/verify/",
        {"to_status": "institutionally_validated", "notes": "x"},
        format="json",
    )
    assert response.status_code == 403
    version = FrameworkVersion.objects.first()
    assert version is not None
    assert client.post(f"{BASE}/versions/{version.pk}/submit/").status_code == 403
    assert client.post(f"{BASE}/versions/{version.pk}/publish/").status_code == 403
    assert not VerificationEvent.objects.exists()


def test_validation_and_publication_workflow(
    loaded: None, validator: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(validator)
    version = FrameworkVersion.objects.get(framework__code="cna-programas", label="acuerdo-02-2020")
    response = client.post(
        f"{BASE}/versions/{version.pk}/verify/",
        {"to_status": "institutionally_validated", "notes": "Cotejado"},
        format="json",
    )
    assert response.status_code == 200, response.json()
    for instrument in version.instruments.all():
        establish_source(instrument)
        client.post(
            f"{BASE}/instruments/{instrument.pk}/verify/",
            {"to_status": "institutionally_validated", "notes": "Cotejado"},
            format="json",
        )
    assert client.post(f"{BASE}/versions/{version.pk}/submit/").json()["status"] == "in_review"
    published = client.post(f"{BASE}/versions/{version.pk}/publish/").json()
    assert published["status"] == "published"
    events = client.get(f"{BASE}/verification-events/", {"version": version.pk}).json()
    assert events["count"] == 1

    # Publishing the new model is blocked while its factors are pending.
    new = FrameworkVersion.objects.get(framework__code="cna-programas", label="acuerdo-01-2025")
    client.post(
        f"{BASE}/versions/{new.pk}/verify/",
        {"to_status": "institutionally_validated", "notes": "Cotejado"},
        format="json",
    )
    client.post(f"{BASE}/versions/{new.pk}/submit/")
    blocked = client.post(f"{BASE}/versions/{new.pk}/publish/")
    assert blocked.status_code == 400
    back = client.post(f"{BASE}/versions/{new.pk}/return-to-draft/", {"notes": "x"}, format="json")
    assert back.json()["status"] == "draft"


def test_resolve_endpoint(
    loaded: None, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(viewer)
    official = client.get(
        f"{BASE}/rules/resolve/",
        {
            "process_type": "cna-acreditacion",
            "reference_date": "2027-02-01",
            "subject_kind": "program",
        },
    ).json()
    assert official["outcome"] == "no_rule"
    assert official["excluded"][0]["reason"] == "rule_not_validated"

    preview = client.get(
        f"{BASE}/rules/resolve/",
        {
            "process_type": "cna-acreditacion",
            "reference_date": "2027-02-01",
            "subject_kind": "program",
            "include_unvalidated": "true",
        },
    ).json()
    assert preview["outcome"] == "resolved"
    assert preview["provisional"] is True
    assert preview["version"]["label"] == "acuerdo-01-2025"

    bad = client.get(
        f"{BASE}/rules/resolve/", {"process_type": "x", "reference_date": "2027-02-01"}
    )
    assert bad.status_code == 400


def test_dataset_is_valid_json() -> None:
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert data["dataset"]["code"] == "co-baseline"


def test_admin_cannot_edit_validated_content(loaded: None, admin: User) -> None:
    from django.contrib import admin as django_admin
    from django.test import RequestFactory

    from apps.regulatory_framework import services

    instrument = RegulatoryInstrument.objects.get(number="1330")
    request = RequestFactory().get("/")
    request.user = admin
    model_admin = django_admin.site._registry[RegulatoryInstrument]
    assert model_admin.has_change_permission(request, instrument)
    services.set_verification_status(
        target="instrument",
        target_id=instrument.pk,
        to_status="institutionally_validated",
        notes="Cotejado",
        actor=admin,
    )
    instrument.refresh_from_db()
    assert not model_admin.has_change_permission(request, instrument)
