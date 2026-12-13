import datetime
import json
from collections.abc import Callable
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.identity.models import User
from apps.regulatory_framework import applicability, services
from apps.regulatory_framework.importer import DatasetError, import_dataset
from apps.regulatory_framework.models import (
    ApplicabilityRule,
    FrameworkNode,
    FrameworkVersion,
    ImportBatch,
    ImportStatus,
    ProcessType,
    PublishedRecordError,
    RegulatoryInstrument,
    VerificationEvent,
    VerificationStatus,
    VersionStatus,
)
from apps.regulatory_framework.tests.helpers import establish_source

pytestmark = pytest.mark.django_db

BASELINE = Path(__file__).resolve().parents[1] / "data" / "baseline-co.json"
PENDING = VerificationStatus.PENDING_VALIDATION
VALIDATED = VerificationStatus.INSTITUTIONALLY_VALIDATED


@pytest.fixture
def importer(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("importer")
    grant(user, ["regulatory_framework.import_dataset"])
    return user


@pytest.fixture
def steward(make_user: Callable[..., User], grant: Callable[..., Any]) -> User:
    user = make_user("steward")
    grant(
        user,
        [
            "regulatory_framework.validate_content",
            "regulatory_framework.change_frameworkversion",
            "regulatory_framework.publish_frameworkversion",
            "regulatory_framework.change_applicabilityrule",
        ],
    )
    return user


@pytest.fixture
def baseline(importer: User) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(BASELINE.read_text(encoding="utf-8"))
    return data


def run(data: dict[str, Any], actor: User, **kwargs: Any) -> Any:
    return import_dataset(json.dumps(data).encode(), file_name="test.json", actor=actor, **kwargs)


def version(framework: str, label: str) -> FrameworkVersion:
    return FrameworkVersion.objects.get(framework__code=framework, label=label)


def validate(actor: User, target: str, record: Any, status: str = VALIDATED) -> None:
    services.set_verification_status(
        target=target, target_id=record.pk, to_status=status, notes="Revisado", actor=actor
    )


def validate_sources(actor: User, v: FrameworkVersion) -> None:
    for instrument in v.instruments.all():
        establish_source(instrument)
        validate(actor, "instrument", instrument)


class TestBaselineImport:
    def test_everything_is_pending_and_nothing_is_published(
        self, baseline: dict[str, Any], importer: User
    ) -> None:
        report = run(baseline, importer)
        assert report.conflicts == []
        assert RegulatoryInstrument.objects.count() == len(baseline["instruments"])
        for model in (RegulatoryInstrument, FrameworkVersion, FrameworkNode, ApplicabilityRule):
            assert not model.objects.exclude(verification_status=PENDING).exists()
        assert set(FrameworkVersion.objects.values_list("status", flat=True)) == {"draft"}
        assert FrameworkNode.objects.filter(version__label="acuerdo-01-2025").count() == 116
        batch = ImportBatch.objects.get()
        assert batch.status == ImportStatus.APPLIED
        assert batch.imported_by == importer
        assert batch.counts["created"] == report.created

    def test_every_instrument_is_traceable(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)
        for instrument in RegulatoryInstrument.objects.all():
            assert instrument.sources.exists(), instrument
            assert instrument.provenance_notes, instrument
        assert not FrameworkNode.objects.filter(source_instrument__isnull=True).exists()

    def test_rerunning_is_idempotent(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)
        counts = (RegulatoryInstrument.objects.count(), FrameworkNode.objects.count())
        report = run(baseline, importer)
        assert report.created == report.updated == 0
        assert (RegulatoryInstrument.objects.count(), FrameworkNode.objects.count()) == counts
        assert ImportBatch.objects.first().status == ImportStatus.UNCHANGED  # type: ignore[union-attr]

    def test_pending_records_are_updated(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)
        baseline["instruments"][0]["summary"] = "Resumen corregido"
        report = run(baseline, importer)
        assert report.updated == 1
        key = baseline["instruments"][0]["number"]
        assert RegulatoryInstrument.objects.get(number=key).summary == "Resumen corregido"

    def test_validated_records_are_never_overwritten(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        instrument = RegulatoryInstrument.objects.get(number="1330")
        services.set_verification_status(
            target="instrument",
            target_id=instrument.pk,
            to_status=VALIDATED,
            notes="Cotejado con el Diario Oficial",
            actor=steward,
        )
        item = next(i for i in baseline["instruments"] if i["number"] == "1330")
        item["official_name"] = "Otro nombre"
        report = run(baseline, importer)
        assert [c["key"] for c in report.conflicts] == ["decreto-1330-2019"]
        instrument.refresh_from_db()
        assert instrument.official_name != "Otro nombre"
        assert instrument.verification_status == VALIDATED

    def test_nodes_of_non_draft_versions_are_not_touched(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        v = version("cna-programas", "acuerdo-01-2025")
        services.submit_for_review(version_id=v.pk, actor=steward)
        baseline["frameworks"][0]["versions"][1]["nodes"][0]["name"] = "Cambiado"
        report = run(baseline, importer)
        assert any(c["kind"] == "node" for c in report.conflicts)
        assert FrameworkNode.objects.get(version=v, code="F1").name != "Cambiado"

    def test_dataset_cannot_validate_content(
        self, baseline: dict[str, Any], importer: User
    ) -> None:
        baseline["instruments"][0]["verification_status"] = "officially_verified"
        with pytest.raises(DatasetError):
            run(baseline, importer)
        assert not RegulatoryInstrument.objects.exists()

    def test_bad_reference_rolls_back_everything(
        self, baseline: dict[str, Any], importer: User
    ) -> None:
        baseline["rules"][0]["source"] = "does-not-exist"
        with pytest.raises(DatasetError):
            run(baseline, importer)
        assert not RegulatoryInstrument.objects.exists()
        assert not ImportBatch.objects.exists()

    def test_dry_run_saves_nothing(self, baseline: dict[str, Any], importer: User) -> None:
        report = run(baseline, importer, dry_run=True)
        assert report.created > 0
        assert report.batch is None
        assert not RegulatoryInstrument.objects.exists()

    def test_import_requires_permission(
        self, baseline: dict[str, Any], make_user: Callable[..., User]
    ) -> None:
        with pytest.raises(PermissionDenied):
            run(baseline, make_user("nobody"))

    def test_management_command(self, importer: User) -> None:
        out = StringIO()
        call_command("load_regulatory_dataset", "--actor", "importer", stdout=out)
        assert "created=" in out.getvalue()
        assert ImportBatch.objects.count() == 1
        with pytest.raises(CommandError):
            call_command("load_regulatory_dataset", "--actor", "missing-user")


class TestVerification:
    def test_change_needs_permission_and_justification(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        instrument = RegulatoryInstrument.objects.first()
        assert instrument is not None
        with pytest.raises(PermissionDenied):
            services.set_verification_status(
                target="instrument",
                target_id=instrument.pk,
                to_status=VALIDATED,
                notes="ok",
                actor=importer,
            )
        with pytest.raises(ValidationError):
            services.set_verification_status(
                target="instrument",
                target_id=instrument.pk,
                to_status=VALIDATED,
                notes="  ",
                actor=steward,
            )
        event = services.set_verification_status(
            target="instrument",
            target_id=instrument.pk,
            to_status=VALIDATED,
            notes="Revisado por la oficina jurídica",
            actor=steward,
        )
        assert (event.from_status, event.to_status, event.actor) == (PENDING, VALIDATED, steward)

    def test_history_is_append_only(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        instrument = RegulatoryInstrument.objects.first()
        assert instrument is not None
        event = services.set_verification_status(
            target="instrument",
            target_id=instrument.pk,
            to_status=VALIDATED,
            notes="Revisado",
            actor=steward,
        )
        event.notes = "Otra cosa"
        with pytest.raises(PublishedRecordError):
            event.save()
        with pytest.raises(PublishedRecordError):
            event.delete()
        with pytest.raises(PublishedRecordError):
            ImportBatch.objects.get().delete()
        assert VerificationEvent.objects.count() == 1

    def test_publication_requires_every_node_validated(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        v = version("cna-programas", "acuerdo-02-2020")
        validate(steward, "version", v)
        validate_sources(steward, v)
        services.submit_for_review(version_id=v.pk, actor=steward)
        services.publish_version(version_id=v.pk, actor=steward)  # no nodes loaded

        new = version("cna-programas", "acuerdo-01-2025")
        validate(steward, "version", new)
        validate_sources(steward, new)
        services.submit_for_review(version_id=new.pk, actor=steward)
        with pytest.raises(ValidationError, match="63"):
            services.publish_version(version_id=new.pk, actor=steward)
        services.return_to_draft(version_id=new.pk, actor=steward, notes="Validar factores")
        assert version("cna-programas", "acuerdo-01-2025").status == VersionStatus.DRAFT

    def test_publication_requires_validated_source_instruments(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        v = version("cna-programas", "acuerdo-02-2020")
        validate(steward, "version", v)
        for instrument in v.instruments.all():
            establish_source(instrument)
        validate(steward, "instrument", v.instruments.get(number="02"))
        services.submit_for_review(version_id=v.pk, actor=steward)
        with pytest.raises(ValidationError) as error:
            services.publish_version(version_id=v.pk, actor=steward)
        assert "04" in " ".join(error.value.messages)  # Acuerdo 04 de 2022 is still pending
        validate(steward, "instrument", v.instruments.get(number="04"))
        services.publish_version(version_id=v.pk, actor=steward)

    def test_configured_standard_can_require_official_verification(
        self, baseline: dict[str, Any], importer: User, steward: User, settings: Any
    ) -> None:
        run(baseline, importer)
        v = version("cna-programas", "acuerdo-02-2020")
        validate(steward, "version", v)
        validate_sources(steward, v)
        services.submit_for_review(version_id=v.pk, actor=steward)
        settings.REGULATORY_MIN_VERIFICATION = "officially_verified"
        with pytest.raises(ValidationError):
            services.publish_version(version_id=v.pk, actor=steward)

    def test_official_verification_needs_its_own_permission(
        self,
        baseline: dict[str, Any],
        importer: User,
        steward: User,
        grant: Callable[..., Any],
    ) -> None:
        run(baseline, importer)
        instrument = RegulatoryInstrument.objects.get(number="1330")
        establish_source(instrument)
        with pytest.raises(PermissionDenied):
            validate(steward, "instrument", instrument, VerificationStatus.OFFICIALLY_VERIFIED)
        grant(steward, ["regulatory_framework.verify_officially"])
        validate(steward, "instrument", instrument, VerificationStatus.OFFICIALLY_VERIFIED)
        instrument.refresh_from_db()
        assert instrument.verification_status == VerificationStatus.OFFICIALLY_VERIFIED

    def test_validated_rule_is_frozen_and_never_deleted(
        self, baseline: dict[str, Any], importer: User, steward: User
    ) -> None:
        run(baseline, importer)
        rule = ApplicabilityRule.objects.first()
        assert rule is not None
        services.set_verification_status(
            target="rule", target_id=rule.pk, to_status=VALIDATED, notes="ok", actor=steward
        )
        rule.refresh_from_db()
        rule.applies_from = datetime.date(2030, 1, 1)
        with pytest.raises(PublishedRecordError):
            rule.save()
        rule.refresh_from_db()
        services.set_rule_active(
            rule_id=rule.pk, is_active=False, notes="Sustituida", actor=steward
        )
        with pytest.raises(PublishedRecordError):
            rule.delete()


def resolve(on: str, subject: str = "program", **kwargs: Any) -> applicability.Resolution:
    return applicability.resolve(
        process_type_code="cna-acreditacion",
        reference_date=datetime.date.fromisoformat(on),
        subject_kind=subject,
        **kwargs,
    )


class TestApplicability:
    @pytest.fixture(autouse=True)
    def _load(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)

    def test_unvalidated_content_is_never_applied_by_default(self) -> None:
        result = resolve("2027-03-01")
        assert result.outcome == applicability.NO_RULE
        assert {e.reason for e in result.excluded} == {"rule_not_validated"}

    def test_provisional_preview_follows_the_transition_dates(self) -> None:
        new = resolve("2027-03-01", include_unvalidated=True)
        assert new.outcome == applicability.RESOLVED
        assert new.version == version("cna-programas", "acuerdo-01-2025")
        assert new.provisional

        old = resolve("2025-05-28", include_unvalidated=True)
        assert old.version == version("cna-programas", "acuerdo-02-2020")

        inst = resolve("2027-03-01", subject="institution", include_unvalidated=True)
        assert inst.version == version("cna-instituciones", "acuerdo-01-2025")

    def test_gap_without_a_rule_is_reported_not_guessed(self) -> None:
        result = resolve("2026-03-01", include_unvalidated=True)
        assert result.outcome == applicability.NO_RULE
        assert result.version is None

    def test_validated_and_published_content_resolves_officially(self, steward: User) -> None:
        v = version("cna-programas", "acuerdo-02-2020")
        validate(steward, "version", v)
        validate_sources(steward, v)
        services.submit_for_review(version_id=v.pk, actor=steward)
        services.publish_version(version_id=v.pk, actor=steward)
        rule = ApplicabilityRule.objects.get(code="cna-acreditacion-program-a02-2020-radicadas")
        validate(steward, "rule", rule)

        # The rule's own source (Acuerdo 01 de 2025) is still pending: no official answer.
        pending_source = resolve("2024-06-01")
        assert pending_source.outcome == applicability.NO_RULE
        assert [e.reason for e in pending_source.excluded] == ["source_not_validated"]

        establish_source(rule.source_instrument)
        validate(steward, "instrument", rule.source_instrument)
        result = resolve("2024-06-01")
        assert result.outcome == applicability.RESOLVED
        assert result.version == v
        assert not result.provisional
        assert result.interpretive  # the art. 72 cut-off date is an interpretation

    def test_textual_rules_are_not_flagged_as_interpretation(self) -> None:
        result = resolve("2027-03-01", include_unvalidated=True)
        assert result.decisive_rules[0].basis == "text"
        assert not result.interpretive

    def test_historical_pin_survives_a_newer_applicable_version(self) -> None:
        old = version("cna-programas", "acuerdo-02-2020")
        # A process filed before the new agreement keeps its version: no difference reported.
        same = resolve("2025-03-01", include_unvalidated=True, pinned_version_id=old.pk)
        assert same.pinned_differs is False
        # Re-resolving at a later date reports the difference; the pin itself is the caller's.
        later = resolve("2027-03-01", include_unvalidated=True, pinned_version_id=old.pk)
        assert later.pinned_differs is True

    def test_pinned_version_is_compared_not_replaced(self) -> None:
        old = version("cna-programas", "acuerdo-02-2020")
        result = resolve("2027-03-01", include_unvalidated=True, pinned_version_id=old.pk)
        assert result.pinned_differs is True
        assert result.pinned_version_id == old.pk

    def test_conflicting_mandatory_rules_are_ambiguous(self) -> None:
        rule = ApplicabilityRule.objects.get(code="cna-acreditacion-program-a01-2025")
        ApplicabilityRule.objects.create(
            code="conflicting",
            process_type=rule.process_type,
            framework_version=version("cna-programas", "acuerdo-02-2020"),
            subject_kind="program",
            applies_from=datetime.date(2027, 1, 1),
            effect="mandatory",
            priority=rule.priority,
            source_instrument=rule.source_instrument,
        )
        result = resolve("2027-03-01", include_unvalidated=True)
        assert result.outcome == applicability.AMBIGUOUS
        assert len(result.options) == 2

    def test_optional_rules_for_several_versions_require_a_choice(self) -> None:
        source = RegulatoryInstrument.objects.get(number="01", year=2025)
        process = ProcessType.objects.get(code="cna-acreditacion")
        for label in ("acuerdo-02-2020", "acuerdo-01-2025"):
            ApplicabilityRule.objects.create(
                code=f"optional-{label}",
                process_type=process,
                framework_version=version("cna-programas", label),
                subject_kind="program",
                applies_from=datetime.date(2025, 5, 29),
                applies_until=datetime.date(2026, 12, 31),
                effect="optional",
                source_instrument=source,
            )
        result = resolve("2026-03-01", include_unvalidated=True)
        assert result.outcome == applicability.CHOICE_REQUIRED
        assert len(result.options) == 2


class TestLegalStatus:
    """The rule's source must be in force on the date the question is asked (``as_of``)."""

    @pytest.fixture(autouse=True)
    def _load(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)

    def test_source_not_yet_in_force_is_excluded(self) -> None:
        result = resolve("2027-03-01", as_of=datetime.date(2025, 1, 1), include_unvalidated=False)
        assert {e.reason for e in result.excluded} == {"source_not_yet_in_force"}
        preview = resolve("2027-03-01", as_of=datetime.date(2025, 1, 1), include_unvalidated=True)
        assert preview.outcome == applicability.RESOLVED and preview.provisional

    def test_repealed_source_stops_grounding_rules_after_its_end_date(self) -> None:
        source = RegulatoryInstrument.objects.get(number="01", year=2025)
        RegulatoryInstrument.objects.filter(pk=source.pk).update(
            legal_status="repealed", effective_until=datetime.date(2030, 12, 31)
        )
        assert resolve("2027-03-01", as_of=datetime.date(2030, 6, 1), include_unvalidated=True)
        later = resolve("2027-03-01", as_of=datetime.date(2031, 1, 1))
        assert {e.reason for e in later.excluded} == {"source_no_longer_in_force"}

    def test_repealed_source_without_end_date_needs_review(self) -> None:
        source = RegulatoryInstrument.objects.get(number="01", year=2025)
        RegulatoryInstrument.objects.filter(pk=source.pk).update(
            legal_status="superseded", effective_until=None
        )
        result = resolve("2027-03-01", as_of=datetime.date(2027, 3, 1))
        assert {e.reason for e in result.excluded} == {"source_end_date_unknown"}

    def test_unverified_legal_status_is_warned(self) -> None:
        result = resolve("2027-03-01", as_of=datetime.date(2027, 3, 1), include_unvalidated=True)
        assert "source_legal_status_unverified" in result.warnings
        assert result.as_of == datetime.date(2027, 3, 1)


class TestDatasetStructure:
    @pytest.fixture(autouse=True)
    def _load(self, baseline: dict[str, Any], importer: User) -> None:
        run(baseline, importer)

    def test_characteristics_hang_from_their_factors(self) -> None:
        programs = version("cna-programas", "acuerdo-01-2025")
        chars = FrameworkNode.objects.filter(version=programs, node_type__code="caracteristica")
        assert chars.count() == 51
        assert chars.get(code="C51").parent is not None
        assert chars.get(code="C51").parent.code == "F12"  # type: ignore[union-attr]
        institutions = version("cna-instituciones", "acuerdo-01-2025")
        assert (
            FrameworkNode.objects.filter(
                version=institutions, node_type__code="caracteristica"
            ).count()
            == 41
        )

    def test_truncated_names_are_flagged_for_completion(self) -> None:
        truncated = FrameworkNode.objects.filter(name__endswith="…")
        assert truncated.exists()
        assert not truncated.exclude(description__icontains="truncado").exists()

    def test_men_quality_conditions_are_loaded_pending(self) -> None:
        men = version("men-condiciones-calidad", "decreto-1330-2019")
        nodes = FrameworkNode.objects.filter(version=men)
        assert nodes.filter(node_type__code="grupo").count() == 2
        assert nodes.filter(node_type__code="condicion", parent__code="CI").count() == 6
        assert nodes.filter(node_type__code="condicion", parent__code="CP").count() == 9
        assert not nodes.exclude(verification_status=PENDING).exists()
        assert men.status == VersionStatus.DRAFT
