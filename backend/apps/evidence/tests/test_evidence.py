import io
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditRecord
from apps.evidence import services
from apps.evidence.models import EvidenceItem, EvidenceVersion
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n" + b"x" * 100 + b"\n%%EOF\n"
ITEMS = "/api/v1/evidence/items/"


def pdf(name: str = "report.pdf", content: bytes = PDF) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content)


@pytest.fixture
def item(admin: User, faculty: OrganizationalUnit) -> EvidenceItem:
    return EvidenceItem.objects.create(name="Acta", responsible_unit=faculty, created_by=admin)


class TestUploads:
    def test_versions_are_sequential_immutable_and_hashed(
        self, admin: User, item: EvidenceItem
    ) -> None:
        v1 = services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)
        v2 = services.add_version(
            item_id=item.pk, upload=pdf(content=PDF + b"more"), notes="r2", actor=admin
        )
        assert (v1.number, v2.number) == (1, 2)
        assert v1.sha256 != v2.sha256 and len(v1.sha256) == 64
        assert EvidenceVersion.objects.filter(item=item).count() == 2
        assert v1.storage_path != "report.pdf" and "report" not in v1.storage_path

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("malware.exe", b"MZ" + b"0" * 50),
            ("fake.pdf", b"not a pdf at all"),
            ("empty.pdf", b""),
            ("binary.txt", b"\xff\xfe\x00\x01" * 100),
        ],
    )
    def test_invalid_files_are_rejected(
        self, admin: User, item: EvidenceItem, name: str, content: bytes
    ) -> None:
        with pytest.raises((PermissionDenied, ValidationError)):
            services.add_version(item_id=item.pk, upload=pdf(name, content), notes="", actor=admin)
        assert not EvidenceVersion.objects.exists()

    def test_size_limit(self, admin: User, item: EvidenceItem, settings: Any) -> None:
        settings.EVIDENCE_MAX_BYTES = 50
        with pytest.raises((PermissionDenied, ValidationError)):
            services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)

    def test_path_traversal_filenames_are_neutralized(
        self, admin: User, item: EvidenceItem
    ) -> None:
        version = services.add_version(
            item_id=item.pk, upload=pdf("../../etc/passwd.pdf"), notes="", actor=admin
        )
        assert version.original_filename == "passwd.pdf"
        assert ".." not in version.storage_path


class TestApiAccess:
    def upload(self, client: Any, item: EvidenceItem) -> Any:
        return client.post(
            f"{ITEMS}{item.pk}/upload/", {"file": io.BytesIO(PDF), "notes": ""}, format="multipart"
        )

    def test_upload_and_authorized_download_are_audited(
        self, client_for: Callable[..., Any], admin: User, item: EvidenceItem
    ) -> None:
        client = client_for(admin)
        # BytesIO has no name: use a real upload object through the test client
        response = client.post(f"{ITEMS}{item.pk}/upload/", {"file": pdf()}, format="multipart")
        assert response.status_code == 201, response.content
        version_id = response.json()["id"]
        download = client.get(f"/api/v1/evidence/versions/{version_id}/download/")
        assert download.status_code == 200
        assert b"".join(download.streaming_content) == PDF
        assert "attachment" in download["Content-Disposition"]
        assert download["X-Content-Type-Options"] == "nosniff"
        assert AuditRecord.objects.filter(action="evidence.download").exists()

    def test_users_cannot_download_outside_their_scope(
        self,
        client_for: Callable[..., Any],
        admin: User,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        item: EvidenceItem,
        other_faculty: OrganizationalUnit,
    ) -> None:
        version = services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)
        outsider = make_user("outsider")
        grant(outsider, ["evidence.view_evidenceitem"], other_faculty)
        url = f"/api/v1/evidence/versions/{version.pk}/download/"
        assert client_for(outsider).get(url).status_code == 404
        assert client_for(outsider).get(ITEMS).json()["count"] == 0
        assert client_for(make_user("nobody")).get(url).status_code == 403
        assert client_for(None).get(url).status_code == 403

    def test_confidential_evidence_needs_its_own_permission(
        self,
        client_for: Callable[..., Any],
        admin: User,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        faculty: OrganizationalUnit,
    ) -> None:
        secret = EvidenceItem.objects.create(
            name="S", responsible_unit=faculty, created_by=admin, confidentiality="confidential"
        )
        version = services.add_version(item_id=secret.pk, upload=pdf(), notes="", actor=admin)
        reader = make_user("reader")
        grant(reader, ["evidence.view_evidenceitem"])
        client = client_for(reader)
        assert client.get(ITEMS).json()["count"] == 0
        assert client.get(f"/api/v1/evidence/versions/{version.pk}/download/").status_code == 404
        grant(reader, ["evidence.view_confidential_evidenceitem"])
        assert client.get(ITEMS).json()["count"] == 1

    def test_non_pdf_content_type_is_ignored_in_favor_of_detection(
        self, client_for: Callable[..., Any], admin: User, item: EvidenceItem
    ) -> None:
        upload = SimpleUploadedFile(
            "evil.pdf", b"<html><script>alert(1)</script></html>", content_type="application/pdf"
        )
        response = client_for(admin).post(
            f"{ITEMS}{item.pk}/upload/", {"file": upload}, format="multipart"
        )
        assert response.status_code == 400


class TestLinksAndVerification:
    def test_link_pins_a_version_to_a_target_and_is_idempotent(
        self, admin: User, item: EvidenceItem, faculty: OrganizationalUnit
    ) -> None:
        v1 = services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)
        link = services.link_evidence(
            version_id=v1.pk,
            target_type="organization.organizationalunit",
            target_id=faculty.pk,
            purpose="supports",
            actor=admin,
        )
        again = services.link_evidence(
            version_id=v1.pk,
            target_type="organization.organizationalunit",
            target_id=faculty.pk,
            purpose="supports",
            actor=admin,
        )
        assert link.pk == again.pk
        assert services.links_for_target(faculty).count() == 1

    def test_link_validations(
        self, admin: User, item: EvidenceItem, make_user: Callable[..., User]
    ) -> None:
        v1 = services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)
        with pytest.raises((PermissionDenied, ValidationError)):
            services.link_evidence(
                version_id=v1.pk, target_type="nope.nope", target_id=1, purpose="", actor=admin
            )
        with pytest.raises((PermissionDenied, ValidationError)):
            services.link_evidence(
                version_id=v1.pk,
                target_type="organization.person",
                target_id=999,
                purpose="",
                actor=admin,
            )
        with pytest.raises((PermissionDenied, ValidationError)):
            services.link_evidence(
                version_id=v1.pk,
                target_type="organization.person",
                target_id=1,
                purpose="",
                actor=make_user("nobody"),
            )

    def test_verification_requires_its_permission(
        self,
        client_for: Callable[..., Any],
        admin: User,
        item: EvidenceItem,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        version = services.add_version(item_id=item.pk, upload=pdf(), notes="", actor=admin)
        user = make_user("reviewer")
        grant(user, ["evidence.view_evidenceitem"])
        url = f"/api/v1/evidence/versions/{version.pk}/verify/"
        assert client_for(user).post(url, {"approve": True}, format="json").status_code == 403
        assert (
            client_for(admin)
            .post(url, {"approve": True}, format="json")
            .json()["verification_status"]
            == "verified"
        )
