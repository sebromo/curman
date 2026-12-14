"""Test helpers for regulatory content that must meet the publication requirements."""

import datetime
import hashlib

from conftest import account_with_person
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.identity.models import User
from apps.regulatory_framework.models import (
    AccessKind,
    InstrumentDocument,
    LegalStatus,
    RegulatoryInstrument,
)
from common.uploads import private_storage


def _user(username: str) -> User:
    user = User.objects.filter(username=username).first()
    return user or account_with_person(username, password=None)


def establish_source(
    instrument: RegulatoryInstrument, *, access_kind: str = AccessKind.OFFICIAL_PUBLISHER
) -> InstrumentDocument:
    """Gives ``instrument`` an established legal status and issue date and a verified copy of
    its text (stored for real, so checksums are genuine). The upload and verification services
    are tested separately in test_source_documents.py."""
    if instrument.legal_status == LegalStatus.UNVERIFIED or instrument.issue_date is None:
        RegulatoryInstrument.objects.filter(pk=instrument.pk).update(
            legal_status=LegalStatus.IN_FORCE,
            issue_date=instrument.issue_date or datetime.date(instrument.year or 2020, 1, 1),
        )
    content = f"Texto oficial de {instrument}".encode()
    path = private_storage().save("regulatory-sources/test", ContentFile(content))
    return InstrumentDocument.objects.create(
        instrument=instrument,
        storage_path=path,
        original_filename="texto.txt",
        content_type="text/plain",
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        access_kind=access_kind,
        publisher="Editor oficial",
        accessed_on=datetime.date(2026, 1, 1),
        uploaded_by=_user("source-librarian"),
        verified_by=_user("source-reviewer"),
        verified_at=timezone.now(),
        verification_notes="Cotejado con el texto completo",
    )
