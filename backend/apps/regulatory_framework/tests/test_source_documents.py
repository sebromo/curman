"""Source documents of regulatory instruments: integrity, verification and publication controls."""

import datetime
import hashlib
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import translation
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.identity.models import User
from apps.regulatory_framework import services
from apps.regulatory_framework.models import (
    AccessKind,
    FrameworkVersion,
    InstrumentDocument,
    LegalStatus,
    PublishedRecordError,
    RegulatoryInstrument,
    VerificationStatus,
)
from apps.regulatory_framework.selectors import publication_blockers
from common.uploads import private_storage

pytestmark = pytest.mark.django_db

BASE = "/api/v1/regulatory"
TEXT = "Artículo 1. Texto oficial completo.\n".encode()
TODAY = datetime.date(2026, 6, 1)


@pytest.fixture
def librarian(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("librarian")
    grant(
        user,
        [
            "regulatory_framework.add_instrumentdocument",
            "regulatory_framework.view_instrumentdocument",
            "regulatory_framework.view_regulatoryinstrument",
        ],
    )
    return user


@pytest.fixture
def reviewer(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("reviewer")
    grant(
        user,
        [
            "regulatory_framework.validate_content",
            "regulatory_framework.verify_officially",
            "regulatory_framework.view_instrumentdocument",
        ],
    )
    return user


def upload(
    instrument: RegulatoryInstrument,
    actor: User,
    content: bytes = TEXT,
    name: str = "acuerdo.txt",
    access_kind: str = AccessKind.OFFICIAL_PUBLISHER,
) -> InstrumentDocument:
    return services.add_instrument_document(
        instrument_id=instrument.pk,
        upload=SimpleUploadedFile(name, content),
        access_kind=access_kind,
        publisher="Diario Oficial",
        accessed_on=TODAY,
        actor=actor,
    )


class TestUpload:
    def test_copy_is_stored_privately_with_its_checksum(
        self, instrument: RegulatoryInstrument, librarian: User
    ) -> None:
        document = upload(instrument, librarian)
        assert document.sha256 == hashlib.sha256(TEXT).hexdigest()
        assert document.storage_path.startswith("regulatory-sources/")
        assert "acuerdo" not in document.storage_path  # user names never become paths
        with private_storage().open(document.storage_path, "rb") as handle:
            assert handle.read() == TEXT
        assert not document.is_verified
        assert AuditRecord.objects.filter(action="regulatory.add_source_document").exists()

    def test_requires_permission(
        self, instrument: RegulatoryInstrument, make_user: Callable[..., User]
    ) -> None:
        with pytest.raises(PermissionDenied):
            upload(instrument, make_user("nobody"))

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("imagen.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20),  # not a document type
            ("falso.pdf", b"not a pdf"),  # content does not match the extension
            ("vacio.txt", b""),
        ],
    )
    def test_rejects_unsupported_or_malformed_files(
        self, instrument: RegulatoryInstrument, librarian: User, name: str, content: bytes
    ) -> None:
        with pytest.raises(ValidationError):
            upload(instrument, librarian, content=content, name=name)
        assert not InstrumentDocument.objects.exists()

    def test_same_file_cannot_be_recorded_twice(
        self, instrument: RegulatoryInstrument, librarian: User
    ) -> None:
        upload(instrument, librarian)
        with pytest.raises(ValidationError):
            upload(instrument, librarian, name="copia.txt")

    def test_access_date_cannot_be_in_the_future(
        self, instrument: RegulatoryInstrument, librarian: User
    ) -> None:
        with pytest.raises(ValidationError):
            services.add_instrument_document(
                instrument_id=instrument.pk,
                upload=SimpleUploadedFile("a.txt", TEXT),
                access_kind=AccessKind.OFFICIAL_PUBLISHER,
                publisher="Diario Oficial",
                accessed_on=datetime.date.today() + datetime.timedelta(days=1),
                actor=librarian,
            )


class TestVerification:
    def test_another_person_verifies_and_the_record_is_then_fixed(
        self, instrument: RegulatoryInstrument, librarian: User, reviewer: User
    ) -> None:
        document = upload(instrument, librarian)
        done = services.verify_instrument_document(
            document_id=document.pk, notes="Cotejado: texto, fechas y vigencia", actor=reviewer
        )
        assert done.verified_by == reviewer and done.verified_at is not None
        with pytest.raises(ValidationError):
            services.verify_instrument_document(document_id=document.pk, notes="x", actor=reviewer)
        done.verification_notes = "Otra cosa"
        with pytest.raises(PublishedRecordError):
            done.save()
        done.refresh_from_db()
        done.publisher = "Otro"
        with pytest.raises(PublishedRecordError):
            done.save()
        with pytest.raises(PublishedRecordError):
            done.delete()

    def test_uploader_cannot_verify_their_own_copy(
        self,
        instrument: RegulatoryInstrument,
        reviewer: User,
        grant: Callable[..., Any],
        settings: Any,
    ) -> None:
        grant(reviewer, ["regulatory_framework.add_instrumentdocument"])
        document = upload(instrument, reviewer)
        with pytest.raises(ValidationError):
            services.verify_instrument_document(document_id=document.pk, notes="x", actor=reviewer)
        settings.REGULATORY_SEPARATE_SOURCE_VERIFIER = False  # an institutional decision
        services.verify_instrument_document(document_id=document.pk, notes="x", actor=reviewer)

    def test_requires_justification_and_permission(
        self, instrument: RegulatoryInstrument, librarian: User, reviewer: User
    ) -> None:
        document = upload(instrument, librarian)
        with pytest.raises(ValidationError):
            services.verify_instrument_document(document_id=document.pk, notes=" ", actor=reviewer)
        with pytest.raises(PermissionDenied):
            services.verify_instrument_document(document_id=document.pk, notes="x", actor=librarian)

    def test_altered_file_cannot_be_verified(
        self, instrument: RegulatoryInstrument, librarian: User, reviewer: User
    ) -> None:
        document = upload(instrument, librarian)
        path = private_storage().path(document.storage_path)
        with open(path, "ab") as handle:
            handle.write(b"modificado")
        with translation.override("en"), pytest.raises(ValidationError, match="checksum"):
            services.verify_instrument_document(document_id=document.pk, notes="x", actor=reviewer)

    def test_official_verification_requires_a_verified_official_copy(
        self, instrument: RegulatoryInstrument, librarian: User, reviewer: User
    ) -> None:
        def make_official() -> None:
            services.set_verification_status(
                target="instrument",
                target_id=instrument.pk,
                to_status=VerificationStatus.OFFICIALLY_VERIFIED,
                notes="Verificado",
                actor=reviewer,
            )

        with pytest.raises(ValidationError):
            make_official()
        secondary = upload(instrument, librarian, access_kind=AccessKind.SECONDARY_COPY)
        services.verify_instrument_document(document_id=secondary.pk, notes="x", actor=reviewer)
        with pytest.raises(ValidationError):  # a secondary copy does not establish authenticity
            make_official()
        official = upload(instrument, librarian, content=TEXT + b"\n", name="oficial.txt")
        with pytest.raises(ValidationError):  # not verified yet
            make_official()
        services.verify_instrument_document(document_id=official.pk, notes="x", actor=reviewer)
        make_official()
        instrument.refresh_from_db()
        assert instrument.verification_status == VerificationStatus.OFFICIALLY_VERIFIED


class TestPublicationBlockers:
    def test_each_missing_element_of_provenance_is_reported(
        self, framework: Any, librarian: User, reviewer: User
    ) -> None:
        source = RegulatoryInstrument.objects.create(
            issuing_authority="Autoridad",
            document_type="agreement",
            number="7",
            year=2024,
            official_name="Fuente",
            verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
        )
        version = FrameworkVersion.objects.create(
            framework=framework,
            label="v9",
            effective_from=datetime.date(2026, 1, 1),
            verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
        )
        version.instruments.add(source)
        with translation.override("en"):
            text = " ".join(publication_blockers(version))
        assert "verified copy" in text
        assert "legal status" in text
        assert "issue date" in text

        document = upload(source, librarian)
        with translation.override("en"):
            assert "verified copy" in " ".join(publication_blockers(version))
        services.verify_instrument_document(document_id=document.pk, notes="x", actor=reviewer)
        RegulatoryInstrument.objects.filter(pk=source.pk).update(
            legal_status=LegalStatus.IN_FORCE, issue_date=datetime.date(2024, 3, 1)
        )
        assert publication_blockers(version) == []


class TestApi:
    def test_upload_verify_and_download(
        self,
        instrument: RegulatoryInstrument,
        librarian: User,
        reviewer: User,
        client_for: Callable[[User | None], APIClient],
    ) -> None:
        response = client_for(librarian).post(
            f"{BASE}/instruments/{instrument.pk}/documents/",
            {
                "file": SimpleUploadedFile("acuerdo.txt", TEXT),
                "access_kind": "official_publisher",
                "publisher": "Diario Oficial",
                "accessed_on": "2026-06-01",
            },
            format="multipart",
        )
        assert response.status_code == 201, response.json()
        document_id = response.json()["id"]
        assert response.json()["sha256"] == hashlib.sha256(TEXT).hexdigest()
        assert response.json()["verified_by_name"] is None

        verified = client_for(reviewer).post(
            f"{BASE}/documents/{document_id}/verify/", {"notes": "Cotejado"}, format="json"
        )
        assert verified.status_code == 200, verified.json()
        assert verified.json()["verified_by_name"]

        download = client_for(reviewer).get(f"{BASE}/documents/{document_id}/download/")
        assert download.status_code == 200
        assert b"".join(download.streaming_content) == TEXT  # type: ignore[attr-defined]
        assert download["X-Content-Type-Options"] == "nosniff"
        assert AuditRecord.objects.filter(action="regulatory.download_source_document").exists()

    def test_unauthorized_calls_are_refused(
        self,
        instrument: RegulatoryInstrument,
        librarian: User,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        client_for: Callable[[User | None], APIClient],
    ) -> None:
        document = upload(instrument, librarian)
        reader = make_user("reader")
        grant(reader, ["regulatory_framework.view_regulatoryinstrument"])
        client = client_for(reader)
        listed = client.get(f"{BASE}/instruments/{instrument.pk}/").json()
        assert listed["documents"][0]["sha256"] == document.sha256  # metadata is visible
        assert client.get(f"{BASE}/documents/{document.pk}/download/").status_code == 403
        assert (
            client.post(
                f"{BASE}/documents/{document.pk}/verify/", {"notes": "x"}, format="json"
            ).status_code
            == 403
        )
        refused = client.post(
            f"{BASE}/instruments/{instrument.pk}/documents/",
            {
                "file": SimpleUploadedFile("b.txt", b"otro"),
                "access_kind": "official_publisher",
                "publisher": "X",
                "accessed_on": "2026-06-01",
            },
            format="multipart",
        )
        assert refused.status_code == 403
        assert client_for(None).get(f"{BASE}/documents/{document.pk}/download/").status_code in (
            401,
            403,
        )
