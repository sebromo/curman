# ruff: noqa: F811  (pytest fixtures imported from test_processes are parameters here)
"""Archived processes: read-only record, retention periods and the archive package."""

import datetime
import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.evidence import services as evidence
from apps.evidence.models import EvidenceItem
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit
from apps.quality_processes import archive, retention, services
from apps.quality_processes.models import (
    Finding,
    ProcessStatus,
    QualityProcess,
    StatusChange,
)
from apps.quality_processes.tests.test_processes import (  # noqa: F401 (fixtures)
    client_for,
    cna,
    coordinator,
    go,
    process,
    program,
)

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n" + b"x" * 100 + b"\n%%EOF\n"


@pytest.fixture
def archived(
    process: QualityProcess, coordinator: User, admin: User, faculty: OrganizationalUnit
) -> QualityProcess:
    services.pin_framework_version(
        process_id=process.pk,
        version_id=None,
        reason="",
        include_unvalidated=False,
        actor=coordinator,
    )
    services.map_requirements(process_id=process.pk, actor=coordinator)
    requirement = process.requirements.order_by("position").first()
    assert requirement is not None
    item = EvidenceItem.objects.create(name="Acta", responsible_unit=faculty, created_by=admin)
    version = evidence.add_version(
        item_id=item.pk, upload=SimpleUploadedFile("acta.pdf", PDF), notes="", actor=admin
    )
    evidence.link_evidence(
        version_id=version.pk,
        target_type="quality_processes.requirement",
        target_id=requirement.pk,
        purpose="Soporte",
        actor=admin,
    )
    QualityProcess.objects.filter(pk=process.pk).update(status=ProcessStatus.CLOSED)
    return go(process, ProcessStatus.ARCHIVED, coordinator)


def test_archived_record_is_read_only(
    archived: QualityProcess, coordinator: User, admin: User
) -> None:
    assert archived.status == ProcessStatus.ARCHIVED
    requirement = archived.requirements.first()
    assert requirement is not None
    requirement.notes = "late edit"
    with pytest.raises(ValidationError):
        requirement.save()
    with pytest.raises(ValidationError):
        Finding.objects.create(
            process=archived,
            kind="observation",
            source="external_decision",
            description="x",
            created_by=coordinator,
        )
    archived.name = "Renamed"
    with pytest.raises(ValidationError):
        archived.save()
    version = EvidenceItem.objects.get(name="Acta").versions.get()
    with pytest.raises(ValidationError):
        evidence.link_evidence(
            version_id=version.pk,
            target_type="quality_processes.qualityprocess",
            target_id=archived.pk,
            purpose="Late",
            actor=admin,
        )
    assert services.allowed_transitions(archived) == []
    # The archived list is the status filter.
    listed = client_for(coordinator).get("/api/v1/quality/processes/?status=archived").json()
    assert [row["id"] for row in listed["results"]] == [archived.pk]
    assert listed["results"][0]["archived_at"] is not None


def test_retention_is_set_by_the_institution_and_never_deletes(
    archived: QualityProcess, coordinator: User, admin: User
) -> None:
    row = client_for(coordinator).get(f"/api/v1/quality/processes/{archived.pk}/").json()
    assert row["retention_until"] is None and row["retention_reached"] is False

    with pytest.raises(PermissionDenied):
        retention.save_rule(
            data={"kind": "accreditation", "retention_years": 10, "basis": "TRD"},
            actor=coordinator,
        )
    created = client_for(admin).post(
        "/api/v1/quality/retention-rules/",
        {"kind": "accreditation", "retention_years": 10, "basis": "Tabla de retención 2026"},
        format="json",
    )
    assert created.status_code == 201, created.json()

    row = client_for(admin).get(f"/api/v1/quality/processes/{archived.pk}/").json()
    today = timezone.localdate()
    assert row["retention_until"] == today.replace(year=today.year + 10).isoformat()
    assert row["retention_reached"] is False

    StatusChange.objects.filter(process=archived, to_status="archived").update(
        occurred_at=timezone.now() - datetime.timedelta(days=11 * 366)
    )
    row = client_for(admin).get(f"/api/v1/quality/processes/{archived.pk}/").json()
    assert row["retention_reached"] is True
    assert QualityProcess.objects.filter(pk=archived.pk).exists()  # nothing is deleted


def test_archive_package_has_dossier_decisions_evidence_and_manifest(
    archived: QualityProcess, coordinator: User, admin: User
) -> None:
    response = client_for(admin).get(f"/api/v1/quality/processes/{archived.pk}/archive-package/")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as package:
        names = set(package.namelist())
        manifest = json.loads(package.read("manifest.json"))
        assert {"dossier/dossier.pdf", "dossier/dossier.xlsx", "decisions/judgments.json"} <= names
        assert manifest["process"]["id"] == archived.pk
        assert [e["item"] for e in manifest["evidence"]] == ["Acta"]
        for entry in manifest["files"]:
            assert hashlib.sha256(package.read(entry["path"])).hexdigest() == entry["sha256"]
        assert package.read(manifest["evidence"][0]["file"]) == PDF


def test_archive_package_only_for_archived_processes(
    process: QualityProcess, coordinator: User
) -> None:
    with pytest.raises(ValidationError):
        archive.package(process, coordinator)
    response = client_for(coordinator).get(
        f"/api/v1/quality/processes/{process.pk}/archive-package/"
    )
    assert response.status_code == 400


def test_confidential_evidence_is_withheld(
    archived: QualityProcess,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
) -> None:
    EvidenceItem.objects.filter(name="Acta").update(confidentiality="confidential")
    reader = make_user("reader")
    grant(reader, ["quality_processes.view_qualityprocess", "evidence.view_evidenceitem"], faculty)
    content, _name = archive.package(archived, reader)
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        manifest = json.loads(package.read("manifest.json"))
        assert manifest["evidence"] == [] and len(manifest["withheld"]) == 1
        assert not any(name.startswith("evidence/") for name in package.namelist())
