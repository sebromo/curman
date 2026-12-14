import datetime
from collections.abc import Callable

import pytest
from conftest import account_with_person
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.identity.models import User
from apps.regulatory_framework import services
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    InstrumentRelation,
    PublishedRecordError,
    RegulatoryFramework,
    RegulatoryInstrument,
    VerificationStatus,
    VersionStatus,
)

pytestmark = pytest.mark.django_db

type NodeFactory = Callable[..., FrameworkNode]


def refreshed(version: FrameworkVersion) -> FrameworkVersion:
    version.refresh_from_db()
    return version


class TestInstruments:
    def test_effective_period_must_be_ordered(self, instrument: RegulatoryInstrument) -> None:
        instrument.effective_from = datetime.date(2026, 1, 1)
        instrument.effective_until = datetime.date(2025, 1, 1)
        with pytest.raises(IntegrityError), transaction.atomic():
            instrument.save()

    def test_identity_is_unique_when_numbered(self, instrument: RegulatoryInstrument) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            RegulatoryInstrument.objects.create(
                issuing_authority=instrument.issuing_authority,
                document_type=instrument.document_type,
                number=instrument.number,
                year=instrument.year,
                official_name="Duplicado",
            )

    def test_instrument_cannot_relate_to_itself(self, instrument: RegulatoryInstrument) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            InstrumentRelation.objects.create(
                source=instrument, target=instrument, relation_type="amends"
            )

    def test_relations_are_directed_and_traceable(self, instrument: RegulatoryInstrument) -> None:
        newer = RegulatoryInstrument.objects.create(
            issuing_authority="Autoridad de prueba",
            document_type="agreement",
            official_name="Nuevo",
        )
        InstrumentRelation.objects.create(source=newer, target=instrument, relation_type="replaces")
        assert list(newer.related_instruments.all()) == [instrument]
        assert list(instrument.related_from.all()) == [newer]

    def test_translations_do_not_replace_the_official_name(
        self, instrument: RegulatoryInstrument
    ) -> None:
        instrument.official_name_en = "Test instrument"
        instrument.save()
        instrument.refresh_from_db()
        assert instrument.official_name == "Instrumento de prueba"
        assert instrument.verification_status == VerificationStatus.PENDING_VALIDATION


class TestNodeHierarchy:
    def test_children_must_be_deeper_than_parent(self, make_node: NodeFactory) -> None:
        factor = make_node("F1", level=0)
        with pytest.raises(ValidationError):
            make_node("F2", level=0, parent=factor)

    def test_valid_hierarchy(self, make_node: NodeFactory) -> None:
        factor = make_node("F1", level=0)
        characteristic = make_node("C1", level=1, parent=factor)
        aspect = make_node("A1", level=2, parent=characteristic)
        assert list(factor.children.all()) == [characteristic]
        assert aspect.parent == characteristic

    def test_node_type_must_belong_to_the_same_framework(
        self, draft_version: FrameworkVersion
    ) -> None:
        other = RegulatoryFramework.objects.create(code="other", domain="other", name="Otro")
        foreign_type = FrameworkNodeType.objects.create(
            framework=other, code="x", name="x", level=0
        )
        with pytest.raises(ValidationError):
            FrameworkNode.objects.create(
                version=draft_version, node_type=foreign_type, code="N", name="N"
            )

    def test_parent_must_belong_to_the_same_version(
        self,
        framework: RegulatoryFramework,
        make_node: NodeFactory,
    ) -> None:
        factor = make_node("F1", level=0)
        other_version = FrameworkVersion.objects.create(framework=framework, label="v2")
        node_type = FrameworkNodeType.objects.get(framework=framework, level=1)
        with pytest.raises(ValidationError):
            FrameworkNode.objects.create(
                version=other_version, node_type=node_type, code="C1", name="C1", parent=factor
            )

    def test_codes_are_unique_within_a_version(self, make_node: NodeFactory) -> None:
        make_node("F1")
        with pytest.raises(IntegrityError), transaction.atomic():
            make_node("F1")


class TestVersionGovernance:
    def test_publication_requires_review_and_a_publisher(
        self, draft_version: FrameworkVersion, publisher: User
    ) -> None:
        with pytest.raises(ValidationError):
            services.publish_version(version_id=draft_version.pk, actor=publisher)
        services.submit_for_review(version_id=draft_version.pk, actor=publisher)
        published = services.publish_version(version_id=draft_version.pk, actor=publisher)
        assert published.status == VersionStatus.PUBLISHED
        assert published.published_by == publisher
        assert published.published_at is not None

    def test_users_without_permission_cannot_publish(self, draft_version: FrameworkVersion) -> None:
        ordinary = account_with_person("ordinary", password="A-strong-password-1")
        draft_version.status = VersionStatus.IN_REVIEW
        draft_version.save()
        with pytest.raises(PermissionDenied):
            services.publish_version(version_id=draft_version.pk, actor=ordinary)
        assert refreshed(draft_version).status == VersionStatus.IN_REVIEW

    def test_unvalidated_content_cannot_be_published(
        self, draft_version: FrameworkVersion, publisher: User
    ) -> None:
        draft_version.verification_status = VerificationStatus.PENDING_VALIDATION
        draft_version.status = VersionStatus.IN_REVIEW
        draft_version.save()
        with pytest.raises(ValidationError):
            services.publish_version(version_id=draft_version.pk, actor=publisher)

    def test_database_rejects_published_version_without_validation(
        self, draft_version: FrameworkVersion
    ) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            FrameworkVersion.objects.filter(pk=draft_version.pk).update(
                status=VersionStatus.PUBLISHED,
                published_at=timezone.now(),
                verification_status=VerificationStatus.PENDING_VALIDATION,
            )

    def test_versions_cannot_skip_review(self, draft_version: FrameworkVersion) -> None:
        draft_version.status = VersionStatus.PUBLISHED
        with pytest.raises(PublishedRecordError):
            draft_version.save()

    def test_published_version_is_immutable(
        self, draft_version: FrameworkVersion, publisher: User
    ) -> None:
        services.submit_for_review(version_id=draft_version.pk, actor=publisher)
        published = services.publish_version(version_id=draft_version.pk, actor=publisher)
        published.description = "changed"
        with pytest.raises(PublishedRecordError):
            published.save()
        published = refreshed(published)
        published.effective_until = datetime.date(2030, 1, 1)
        with pytest.raises(PublishedRecordError):
            published.save()
        with pytest.raises(PublishedRecordError):
            published.delete()

    def test_published_structure_cannot_change(
        self,
        make_node: NodeFactory,
        draft_version: FrameworkVersion,
        publisher: User,
    ) -> None:
        node = make_node("F1")
        services.submit_for_review(version_id=draft_version.pk, actor=publisher)
        services.publish_version(version_id=draft_version.pk, actor=publisher)
        node.name = "changed"
        with pytest.raises(PublishedRecordError):
            node.save()
        with pytest.raises(PublishedRecordError):
            node.delete()
        with pytest.raises(PublishedRecordError):
            make_node("F2")

    def test_stale_version_instance_cannot_bypass_the_lock(
        self,
        make_node: NodeFactory,
        draft_version: FrameworkVersion,
        publisher: User,
    ) -> None:
        stale_node = make_node("F1")
        services.submit_for_review(version_id=draft_version.pk, actor=publisher)
        services.publish_version(version_id=draft_version.pk, actor=publisher)
        assert stale_node.version.status == VersionStatus.DRAFT  # cached instance is stale
        with pytest.raises(PublishedRecordError):
            stale_node.save()

    def test_new_version_supersedes_the_previous_one(
        self, framework: RegulatoryFramework, draft_version: FrameworkVersion, publisher: User
    ) -> None:
        services.submit_for_review(version_id=draft_version.pk, actor=publisher)
        services.publish_version(version_id=draft_version.pk, actor=publisher)
        successor = FrameworkVersion.objects.create(
            framework=framework,
            label="v2",
            effective_from=datetime.date(2027, 1, 1),
            verification_status=VerificationStatus.OFFICIALLY_VERIFIED,
            supersedes=draft_version,
        )
        successor.instruments.set(draft_version.instruments.all())
        services.submit_for_review(version_id=successor.pk, actor=publisher)
        services.publish_version(version_id=successor.pk, actor=publisher)

        previous = refreshed(draft_version)
        assert previous.status == VersionStatus.SUPERSEDED
        assert previous.effective_until == datetime.date(2026, 12, 31)
        assert refreshed(successor).status == VersionStatus.PUBLISHED
        assert previous.superseded_by == successor

    def test_a_version_cannot_supersede_itself(self, draft_version: FrameworkVersion) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            FrameworkVersion.objects.filter(pk=draft_version.pk).update(supersedes=draft_version)


@pytest.mark.spanish_catalog
def test_citation_uses_the_translated_instrument_type(instrument: RegulatoryInstrument) -> None:
    from django.utils import translation

    with translation.override("es"):
        assert str(instrument) == "Autoridad de prueba Acuerdo 01 2025"
    with translation.override("en"):
        assert str(instrument) == "Autoridad de prueba Agreement 01 2025"
