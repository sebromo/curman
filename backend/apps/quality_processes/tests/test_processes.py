"""Quality processes: lifecycle, version pinning, requirements, decisions and follow-up."""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.curriculum.models import AcademicProgram
from apps.evaluation_engine.models import EvaluationCriterion, EvaluationModel
from apps.identity.models import User
from apps.improvement_plans.models import ImprovementPlan
from apps.organization.models import OrganizationalUnit, Person
from apps.quality_processes import services
from apps.quality_processes.models import (
    Finding,
    ProcessStatus,
    QualityProcess,
    Requirement,
    StatusChange,
)
from apps.regulatory_framework.models import (
    ApplicabilityRule,
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    ProcessType,
    RegulatoryFramework,
    RegulatoryInstrument,
    ResolutionRecord,
)

pytestmark = pytest.mark.django_db
VALIDATED = "institutionally_validated"
ALL = [
    f"quality_processes.{a}_{m}"
    for a in ("view", "add", "change")
    for m in ("qualityprocess", "participant", "requirement", "finding", "externaldecision")
] + [
    "quality_processes.transition_qualityprocess",
    "quality_processes.approve_qualityprocess",
    "improvement_plans.add_improvementplan",
    "improvement_plans.add_improvementaction",
    "evaluation_engine.add_evaluation",
]


@pytest.fixture
def program(faculty: OrganizationalUnit) -> AcademicProgram:
    return AcademicProgram.objects.create(
        code="TDS",
        name="Tecnología en Desarrollo de Software",
        level="technological",
        modality="on_site",
        unit=faculty,
    )


@pytest.fixture
def cna() -> dict[str, Any]:
    instrument = RegulatoryInstrument.objects.create(
        issuing_authority="CESU",
        document_type="agreement",
        number="01",
        year=2025,
        official_name="Acuerdo",
        verification_status=VALIDATED,
        legal_status="in_force",
        effective_from=datetime.date(2025, 5, 29),
    )
    framework = RegulatoryFramework.objects.create(code="cna-p", domain="cna", name="CNA programas")
    factor = FrameworkNodeType.objects.create(framework=framework, code="factor", name="F", level=0)
    char = FrameworkNodeType.objects.create(framework=framework, code="car", name="C", level=1)
    version = FrameworkVersion.objects.create(
        framework=framework,
        label="a01-2025",
        effective_from=datetime.date(2025, 5, 29),
    )
    f1 = FrameworkNode.objects.create(
        version=version, node_type=factor, code="F1", name="Factor 1", position=1
    )
    FrameworkNode.objects.create(
        version=version, node_type=char, parent=f1, code="C1", name="Car 1", position=2
    )
    FrameworkNode.objects.create(
        version=version, node_type=char, parent=f1, code="C2", name="Car 2", position=3
    )
    FrameworkVersion.objects.filter(pk=version.pk).update(
        status="published", verification_status=VALIDATED, published_at=timezone.now()
    )
    process_type = ProcessType.objects.create(
        code="cna-acreditacion", domain="cna", name="Acreditación"
    )
    ApplicabilityRule.objects.create(
        code="r1",
        process_type=process_type,
        framework_version=version,
        subject_kind="program",
        applies_from=datetime.date(2027, 1, 1),
        effect="mandatory",
        priority=10,
        source_instrument=instrument,
        verification_status=VALIDATED,
    )
    version.refresh_from_db()
    return {"version": version, "type": process_type}


@pytest.fixture
def coordinator(
    make_user: Callable[..., User], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> User:
    user = make_user("coordinator")
    grant(user, ALL, faculty)
    return user


@pytest.fixture
def process(coordinator: User, program: AcademicProgram, cna: dict[str, Any]) -> QualityProcess:
    return services.create_process(
        data={
            "kind": "accreditation",
            "process_type": cna["type"],
            "subject_kind": "program",
            "program": program,
            "name": "Acreditación TDS 2027",
            "reference_date": datetime.date(2027, 3, 1),
        },
        actor=coordinator,
    )


def go(process: QualityProcess, to: str, actor: User, **kw: Any) -> QualityProcess:
    return services.transition(process_id=process.pk, to_status=to, actor=actor, **kw)


def test_create_defaults_unit_to_program_unit(
    process: QualityProcess, faculty: OrganizationalUnit
) -> None:
    assert process.responsible_unit == faculty and process.status == ProcessStatus.DRAFT


def test_kind_must_match_procedure_domain(coordinator: User, program: AcademicProgram) -> None:
    men = ProcessType.objects.create(code="men-rc", domain="men", name="RC")
    with pytest.raises(ValidationError):
        services.create_process(
            data={
                "kind": "accreditation",
                "process_type": men,
                "subject_kind": "program",
                "program": program,
                "name": "X",
            },
            actor=coordinator,
        )


def test_create_outside_scope_is_refused(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    other_faculty: OrganizationalUnit,
    program: AcademicProgram,
    cna: dict[str, Any],
) -> None:
    outsider = make_user("outsider")
    grant(outsider, ALL, other_faculty)
    with pytest.raises(PermissionDenied):
        services.create_process(
            data={
                "kind": "accreditation",
                "process_type": cna["type"],
                "subject_kind": "program",
                "program": program,
                "name": "X",
            },
            actor=outsider,
        )


def test_pin_uses_engine_and_records_resolution(
    process: QualityProcess, coordinator: User, cna: dict[str, Any]
) -> None:
    pinned = services.pin_framework_version(process_id=process.pk, actor=coordinator)
    assert pinned.framework_version == cna["version"]
    assert pinned.pin_resolution is not None and pinned.pin_provisional is False
    assert ResolutionRecord.objects.count() == 1


def test_choosing_another_version_needs_reason(
    process: QualityProcess, coordinator: User, cna: dict[str, Any]
) -> None:
    other = FrameworkVersion.objects.create(framework=cna["version"].framework, label="draft")
    with pytest.raises(ValidationError):
        services.pin_framework_version(
            process_id=process.pk, version_id=other.pk, actor=coordinator
        )
    pinned = services.pin_framework_version(
        process_id=process.pk, version_id=other.pk, reason="Decisión del comité", actor=coordinator
    )
    assert pinned.pin_provisional is True  # a draft version is never official


def _to_review(process: QualityProcess, actor: User, person: Person) -> QualityProcess:
    services.pin_framework_version(process_id=process.pk, actor=actor)
    go(process, "planning", actor)
    with pytest.raises(ValidationError, match="coordina"):
        go(process, "active", actor)
    from apps.quality_processes.models import Participant

    Participant.objects.create(process=process, person=person, role="coordinator")
    go(process, "active", actor)
    with pytest.raises(ValidationError):
        go(process, "evidence_collection", actor)
    assert services.map_requirements(process_id=process.pk, actor=actor) == 3
    assert services.map_requirements(process_id=process.pk, actor=actor) == 0  # idempotent
    go(process, "evidence_collection", actor)
    go(process, "evaluation", actor)
    go(process, "consolidation", actor)
    with pytest.raises(ValidationError):
        go(process, "review", actor)
    Requirement.objects.filter(process=process).update(status="ready")
    Finding.objects.create(
        process=process, kind="weakness", description="Baja producción", created_by=actor
    )
    Finding.objects.create(
        process=process, kind="strength", description="Proyecto educativo", created_by=actor
    )
    return go(process, "review", actor)


def test_full_external_lifecycle(
    process: QualityProcess, coordinator: User, person: Person
) -> None:
    _to_review(process, coordinator, person)
    go(process, "approved", coordinator)
    # Content is frozen after approval.
    with pytest.raises(ValidationError):
        Finding.objects.create(
            process=process, kind="strength", description="x", created_by=coordinator
        )
    with pytest.raises(ValidationError):
        go(process, "submitted", coordinator)  # needs the filing date
    go(
        process,
        "submitted",
        coordinator,
        submitted_on=datetime.date(2027, 3, 1),
        external_reference="RAD-1",
    )
    with pytest.raises(ValidationError):
        go(process, "closed", coordinator)  # needs the decision
    services.record_decision(
        process_id=process.pk,
        data={
            "outcome": "granted",
            "resolution_number": "123",
            "resolution_date": datetime.date(2028, 1, 10),
            "valid_years": 6,
            "valid_until": datetime.date(2034, 1, 10),
        },
        recommendations=["Fortalecer la investigación"],
        actor=coordinator,
    )
    go(process, "closed", coordinator)
    go(process, "archived", coordinator)
    assert StatusChange.objects.filter(process=process).count() == 10
    recommendation = Finding.objects.get(kind="recommendation")
    assert recommendation.source == "external_decision"


def test_backward_move_needs_notes(process: QualityProcess, coordinator: User) -> None:
    go(process, "planning", coordinator)
    with pytest.raises(ValidationError):
        go(process, "draft", coordinator)
    go(process, "draft", coordinator, notes="Replanear")


def test_illegal_jump_is_refused(process: QualityProcess, coordinator: User) -> None:
    with pytest.raises(ValidationError):
        go(process, "approved", coordinator)


def test_approval_needs_its_permission(
    process: QualityProcess,
    coordinator: User,
    person: Person,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
) -> None:
    _to_review(process, coordinator, person)
    helper = make_user("helper")
    grant(helper, [p for p in ALL if p != "quality_processes.approve_qualityprocess"], faculty)
    with pytest.raises(PermissionDenied):
        go(process, "approved", helper)


def test_provisional_pin_blocks_approval(
    process: QualityProcess, coordinator: User, person: Person
) -> None:
    _to_review(process, coordinator, person)
    QualityProcess.objects.filter(pk=process.pk).update(pin_provisional=True)
    with pytest.raises(ValidationError, match="provisional"):
        go(process, "approved", coordinator)


def test_improvement_plan_from_findings(
    process: QualityProcess, coordinator: User, person: Person
) -> None:
    _to_review(process, coordinator, person)
    weakness = Finding.objects.get(kind="weakness")
    strength = Finding.objects.get(kind="strength")
    with pytest.raises(ValidationError):
        services.create_improvement_plan(
            process_id=process.pk,
            finding_ids=[strength.pk],
            title="Plan",
            start_date=datetime.date(2027, 4, 1),
            end_date=datetime.date(2028, 4, 1),
            actor=coordinator,
        )
    plan_id = services.create_improvement_plan(
        process_id=process.pk,
        finding_ids=[weakness.pk],
        title="Plan de mejoramiento TDS",
        start_date=datetime.date(2027, 4, 1),
        end_date=datetime.date(2028, 4, 1),
        actor=coordinator,
    )
    plan = ImprovementPlan.objects.get(pk=plan_id)
    assert plan.origin == "accreditation" and plan.actions.count() == 1
    weakness.refresh_from_db()
    assert weakness.improvement_plan_id == plan_id and weakness.improvement_action_id


def test_evaluation_started_with_published_model(
    process: QualityProcess, coordinator: User, person: Person, cna: dict[str, Any]
) -> None:
    model = EvaluationModel.objects.create(
        code="m", name="Modelo", framework_version=cna["version"]
    )
    EvaluationCriterion.objects.create(model=model, code="F1", name="F1", weight=Decimal(100))
    EvaluationModel.objects.filter(pk=model.pk).update(status="published")
    services.pin_framework_version(process_id=process.pk, actor=coordinator)
    services.set_evaluation_model(process_id=process.pk, model_id=model.pk, actor=coordinator)
    from apps.quality_processes.models import Participant

    Participant.objects.create(process=process, person=person, role="coordinator")
    for status in ("planning", "active"):
        go(process, status, coordinator)
    services.map_requirements(process_id=process.pk, actor=coordinator)
    go(process, "evidence_collection", coordinator)
    moved = go(process, "evaluation", coordinator)
    assert moved.evaluation is not None
    with pytest.raises(ValidationError, match="evalua"):
        go(process, "consolidation", coordinator)


# --- API ---------------------------------------------------------------------------------------


def client_for(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c


def test_api_flow_and_readiness(
    coordinator: User, program: AcademicProgram, cna: dict[str, Any]
) -> None:
    c = client_for(coordinator)
    r = c.post(
        "/api/v1/quality/processes/",
        {
            "kind": "accreditation",
            "process_type": cna["type"].pk,
            "subject_kind": "program",
            "program": program.pk,
            "name": "Acreditación",
            "reference_date": "2027-03-01",
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    pid = r.json()["id"]
    # Relations that are not set are labelled null, never with a Python repr.
    assert r.json()["period_label"] is None
    assert r.json()["program_label"] == str(program)
    assert (
        c.post(f"/api/v1/quality/processes/{pid}/pin-version/", {}, format="json").status_code
        == 200
    )
    assert c.post(f"/api/v1/quality/processes/{pid}/map-requirements/").json() == {"created": 3}
    readiness = c.get(f"/api/v1/quality/processes/{pid}/readiness/").json()
    assert readiness["requirement_count"] == 3 and readiness["ready_percent"] == 0
    assert any(t["to"] == "planning" and t["blockers"] == [] for t in readiness["transitions"])
    req = c.get(f"/api/v1/quality/requirements/?process={pid}").json()["results"][1]
    bad = c.patch(
        f"/api/v1/quality/requirements/{req['id']}/", {"status": "not_applicable"}, format="json"
    )
    assert bad.status_code == 400
    ok = c.patch(
        f"/api/v1/quality/requirements/{req['id']}/",
        {"status": "not_applicable", "not_applicable_reason": "No aplica al nivel"},
        format="json",
    )
    assert ok.status_code == 200
    dossier = c.get(f"/api/v1/quality/processes/{pid}/dossier/").json()
    assert len(dossier["requirements"]) == 3


def test_process_creation_can_link_closed_history(
    coordinator: User,
    process: QualityProcess,
    program: AcademicProgram,
    cna: dict[str, Any],
) -> None:
    QualityProcess.objects.filter(pk=process.pk).update(status=ProcessStatus.CLOSED)
    c = client_for(coordinator)
    response = c.post(
        "/api/v1/quality/processes/",
        {
            "kind": "accreditation",
            "process_type": cna["type"].pk,
            "subject_kind": "program",
            "program": program.pk,
            "name": "Renovación TDS",
            "reference_date": "2028-03-01",
            "observation_start": "2024-01-01",
            "observation_end": "2027-12-31",
            "previous_processes": [process.pk],
            "previous_process_relation": "renewal",
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    process_id = response.json()["id"]
    assert response.json()["observation_start"] == "2024-01-01"
    links = c.get(f"/api/v1/quality/processes/{process_id}/previous-processes/")
    assert links.status_code == 200
    assert links.json()["results"][0]["previous_process"] == process.pk
    assert links.json()["results"][0]["previous_process_relation"] == "renewal"


def test_process_creation_rejects_reversed_observation_window(
    coordinator: User, program: AcademicProgram, cna: dict[str, Any]
) -> None:
    response = client_for(coordinator).post(
        "/api/v1/quality/processes/",
        {
            "kind": "accreditation",
            "process_type": cna["type"].pk,
            "subject_kind": "program",
            "program": program.pk,
            "name": "Acreditación TDS",
            "observation_start": "2027-01-01",
            "observation_end": "2026-12-31",
        },
        format="json",
    )
    assert response.status_code == 400


def test_process_observation_window_can_be_updated(
    coordinator: User, process: QualityProcess
) -> None:
    response = client_for(coordinator).patch(
        f"/api/v1/quality/processes/{process.pk}/",
        {"observation_start": "2024-01-01", "observation_end": "2026-12-31"},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["observation_start"] == "2024-01-01"
    assert response.json()["observation_end"] == "2026-12-31"


def test_link_previous_process_endpoint(
    coordinator: User,
    process: QualityProcess,
    program: AcademicProgram,
    cna: dict[str, Any],
) -> None:
    QualityProcess.objects.filter(pk=process.pk).update(status=ProcessStatus.CLOSED)
    current = services.create_process(
        data={
            "kind": "accreditation",
            "process_type": cna["type"],
            "subject_kind": "program",
            "program": program,
            "name": "Nueva acreditación TDS",
        },
        actor=coordinator,
    )
    response = client_for(coordinator).post(
        f"/api/v1/quality/processes/{current.pk}/link-previous-processes/",
        {"previous_processes": [process.pk], "previous_process_relation": "continuity"},
        format="json",
    )
    assert response.status_code == 200, response.json()
    assert response.json()["results"][0]["previous_process"] == process.pk


def test_process_creation_rejects_active_previous_process(
    coordinator: User,
    process: QualityProcess,
    program: AcademicProgram,
    cna: dict[str, Any],
) -> None:
    response = client_for(coordinator).post(
        "/api/v1/quality/processes/",
        {
            "kind": "accreditation",
            "process_type": cna["type"].pk,
            "subject_kind": "program",
            "program": program.pk,
            "name": "Nueva acreditación TDS",
            "previous_processes": [process.pk],
        },
        format="json",
    )
    assert response.status_code == 400


def test_api_refuses_out_of_scope_users(
    process: QualityProcess,
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    other_faculty: OrganizationalUnit,
) -> None:
    outsider = make_user("outsider")
    grant(outsider, ALL, other_faculty)
    c = client_for(outsider)
    assert c.get(f"/api/v1/quality/processes/{process.pk}/").status_code == 404
    assert c.get(f"/api/v1/quality/processes/{process.pk}/previous-processes/").status_code == 404
    assert (
        c.post(
            f"/api/v1/quality/processes/{process.pk}/link-previous-processes/",
            {"previous_processes": [], "previous_process_relation": "continuity"},
            format="json",
        ).status_code
        == 404
    )
    assert (
        c.post(
            f"/api/v1/quality/processes/{process.pk}/transition/",
            {"to_status": "planning"},
            format="json",
        ).status_code
        == 404
    )
    assert c.get("/api/v1/quality/processes/").json()["count"] == 0


def test_superuser_without_person_has_no_activities_assigned(admin: User) -> None:
    # Activities are assigned to people; only a superuser may have no person.
    from apps.quality_processes import activity_services

    assert not activity_services.assigned_to(admin).exists()
