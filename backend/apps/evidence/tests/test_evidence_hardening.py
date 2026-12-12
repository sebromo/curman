"""Content inspection, categories, reasoned reviews, separation of duties and reuse."""

import io
import zipfile
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.evidence import services
from apps.evidence.models import EvidenceCategory, EvidenceItem, EvidenceReview
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def office(
    extension: str, extra: dict[str, bytes] | None = None, part: str = "word/document.xml"
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(part, "<doc/>")
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def item(admin: User, faculty: OrganizationalUnit) -> EvidenceItem:
    return EvidenceItem.objects.create(name="Acta", responsible_unit=faculty, created_by=admin)


def upload(actor: User, item: EvidenceItem, name: str, content: bytes) -> Any:
    return services.add_version(
        item_id=item.pk, upload=SimpleUploadedFile(name, content), notes="", actor=actor
    )


class TestContent:
    def test_valid_office_document_is_accepted(self, admin: User, item: EvidenceItem) -> None:
        assert upload(admin, item, "acta.docx", office(".docx")).number == 1
        assert (
            upload(admin, item, "datos.xlsx", office(".xlsx", part="xl/workbook.xml")).number == 2
        )

    @pytest.mark.parametrize(
        ("name", "content"),
        [
            ("macro.docx", office(".docx", {"word/vbaProject.bin": b"x"})),
            ("wrong.xlsx", office(".xlsx")),  # a Word package renamed to .xlsx
            ("plain.docx", b"PK\x03\x04garbage"),
            ("script.pdf", PDF.replace(b"/Catalog", b"/Catalog /OpenAction << /S /JavaScript >>")),
            ("launch.pdf", PDF.replace(b"/Catalog", b"/Catalog /Launch")),
            ("cut.pdf", b"%PDF-1.7\n1 0 obj"),
            ("nul.csv", b"a,b\n1,\x002\n"),
            ("latin1.txt", "año".encode("latin-1") * 10),
            ("fake.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 20),
        ],
    )
    def test_dangerous_or_mismatched_content_is_rejected(
        self, admin: User, item: EvidenceItem, name: str, content: bytes
    ) -> None:
        with pytest.raises(ValidationError):
            upload(admin, item, name, content)

    def test_decompression_bomb_is_rejected(
        self, admin: User, item: EvidenceItem, settings: Any
    ) -> None:
        settings.EVIDENCE_MAX_UNZIPPED_BYTES = 1000
        content = office(".docx", {"word/big.xml": b"0" * 5000})
        with pytest.raises(ValidationError):
            upload(admin, item, "big.docx", content)

    def test_utf8_text_with_multibyte_at_chunk_boundary(
        self, admin: User, item: EvidenceItem
    ) -> None:
        text = ("x" * (64 * 1024 - 1) + "ñ" + "fin").encode()
        assert upload(admin, item, "notas.txt", text).content_type == "text/plain"


class TestReviews:
    def test_rejection_needs_notes_and_history_is_kept(
        self,
        admin: User,
        item: EvidenceItem,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        uploader = make_user("uploader")
        grant(uploader, ["evidence.add_evidenceversion", "evidence.verify_evidenceversion"])
        version = upload(uploader, item, "acta.pdf", PDF)
        reviewer = make_user("reviewer")
        grant(reviewer, ["evidence.verify_evidenceversion"])
        with pytest.raises(ValidationError):
            services.verify_version(version_id=version.pk, approve=False, actor=reviewer)
        services.verify_version(
            version_id=version.pk, approve=False, notes="Ilegible", actor=reviewer
        )
        with pytest.raises(ValidationError):  # changing a decision needs notes
            services.verify_version(version_id=version.pk, approve=True, actor=reviewer)
        services.verify_version(
            version_id=version.pk, approve=True, notes="Nueva lectura", actor=reviewer
        )
        assert list(EvidenceReview.objects.values_list("decision", flat=True)) == [
            "verified",
            "rejected",
        ]

    def test_uploader_cannot_verify_own_upload(
        self,
        item: EvidenceItem,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        settings: Any,
    ) -> None:
        user = make_user("both")
        grant(user, ["evidence.add_evidenceversion", "evidence.verify_evidenceversion"])
        version = upload(user, item, "acta.pdf", PDF)
        with pytest.raises(ValidationError):
            services.verify_version(version_id=version.pk, approve=True, actor=user)
        settings.EVIDENCE_SEPARATE_VERIFIER = False
        services.verify_version(version_id=version.pk, approve=True, actor=user)


class TestCategoriesAndReuse:
    def test_inactive_category_cannot_be_assigned(
        self, admin: User, faculty: OrganizationalUnit
    ) -> None:
        old = EvidenceCategory.objects.create(code="old", name="Antigua", is_active=False)
        c = APIClient()
        c.force_authenticate(admin)
        r = c.post(
            "/api/v1/evidence/items/",
            {"name": "X", "responsible_unit": faculty.pk, "category": old.pk},
            format="json",
        )
        assert r.status_code == 400

    def test_usages_list_every_link(
        self, admin: User, item: EvidenceItem, faculty: OrganizationalUnit
    ) -> None:
        version = upload(admin, item, "acta.pdf", PDF)
        services.link_evidence(
            version_id=version.pk,
            target_type="organization.organizationalunit",
            target_id=faculty.pk,
            purpose="Soporte",
            actor=admin,
        )
        c = APIClient()
        c.force_authenticate(admin)
        rows = c.get(f"/api/v1/evidence/items/{item.pk}/usages/").json()
        assert rows[0]["target_type"] == "organization.organizationalunit"
        assert rows[0]["purpose"] == "Soporte"


class TestLinkScope:
    def test_link_requires_change_permission_within_the_target_unit(
        self,
        admin: User,
        item: EvidenceItem,
        faculty: OrganizationalUnit,
        dept: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        version = upload(admin, item, "acta.pdf", PDF)
        user = make_user("scoped")
        grant(
            user,
            ["organization.change_organizationalunit", "evidence.view_evidenceitem"],
            dept,
        )
        item.responsible_unit = dept
        item.save()
        services.link_evidence(
            version_id=version.pk,
            target_type="organization.organizationalunit",
            target_id=dept.pk,
            purpose="",
            actor=user,
        )
        from django.core.exceptions import PermissionDenied

        with pytest.raises(PermissionDenied):  # the parent faculty is outside the user's scope
            services.link_evidence(
                version_id=version.pk,
                target_type="organization.organizationalunit",
                target_id=faculty.pk,
                purpose="",
                actor=user,
            )

    def test_unlisted_record_types_cannot_be_targets(self, admin: User, item: EvidenceItem) -> None:
        version = upload(admin, item, "acta.pdf", PDF)
        with pytest.raises(ValidationError):
            services.link_evidence(
                version_id=version.pk,
                target_type="identity.user",
                target_id=admin.pk,
                purpose="",
                actor=admin,
            )
