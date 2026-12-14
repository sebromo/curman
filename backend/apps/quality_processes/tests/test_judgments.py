"""Individual assessments, deliberation and formal judgments: distinct records, independent
assessments, no automatic averaging, immutability of approved judgments and controlled
corrections."""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone, translation
from rest_framework.test import APIClient

from apps.evaluation_engine.models import EvaluationModel, ScaleLevel
from apps.identity.models import User
from apps.organization.models import (
    Committee,
    CommitteeMembership,
    OrganizationalUnit,
    Person,
)
from apps.quality_processes import judgment_services as js
from apps.quality_processes import services
from apps.quality_processes.models import (
    AcademicJudgment,
    AssessmentStatus,
    Finding,
    JudgmentStatus,
    Participant,
    ProcessSnapshot,
    ProcessStatus,
    QualityProcess,
    Requirement,
)
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    RegulatoryFramework,
)
from common.testing import link_account

pytestmark = pytest.mark.django_db

ASSESSOR = [
    "quality_processes.view_individualassessment",
    "quality_processes.add_individualassessment",
    "quality_processes.change_individualassessment",
    "quality_processes.view_deliberation",
    "quality_processes.add_deliberationentry",
    "quality_processes.view_qualityprocess",
]
COORDINATOR = [
    f"quality_processes.{a}_{m}"
    for a in ("view", "add", "change")
    for m in (
        "qualityprocess",
        "assessmentassignment",
        "individualassessment",
        "deliberation",
        "deliberationentry",
        "academicjudgment",
        "finding",
        "requirement",
    )
] + [
    "quality_processes.review_individualassessment",
    "quality_processes.close_deliberation",
    "quality_processes.approve_academicjudgment",
    "quality_processes.transition_qualityprocess",
    "quality_processes.approve_qualityprocess",
]


@pytest.fixture
def setup(
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    faculty: OrganizationalUnit,
) -> dict[str, Any]:
    framework = RegulatoryFramework.objects.create(code="se", domain="cna", name="SE")
    ntype = FrameworkNodeType.objects.create(framework=framework, code="f", name="F", level=0)
    version = FrameworkVersion.objects.create(
        framework=framework, label="v1", effective_from=datetime.date(2025, 1, 1)
    )
    nodes = [
        FrameworkNode.objects.create(
            version=version, node_type=ntype, code=f"F{i}", name=f"Factor {i}", position=i
        )
        for i in (1, 2)
    ]
    model = EvaluationModel.objects.create(code="m", name="Model")
    for value, label in ((1, "Bajo"), (3, "Medio"), (5, "Alto")):
        ScaleLevel.objects.create(model=model, value=Decimal(value), label=label)
    EvaluationModel.objects.filter(pk=model.pk).update(status="published")
    coordinator = make_user("coord")
    grant(coordinator, COORDINATOR, faculty)
    process = QualityProcess.objects.create(
        kind="self_evaluation",
        subject_kind="institution",
        responsible_unit=faculty,
        name="Autoevaluación 2026",
        evaluation_model_id=model.pk,
        framework_version=version,
        status=ProcessStatus.EVALUATION,
        judgment_depth=0,
        created_by=coordinator,
    )
    reqs = [
        Requirement.objects.create(
            process=process, framework_node=n, code=n.code, name=n.name, position=n.position
        )
        for n in nodes
    ]
    committee = Committee.objects.create(
        name="Comité", committee_type="self_evaluation", responsible_unit=faculty
    )
    people: dict[str, tuple[User, Person]] = {}
    for name in ("ana", "beto", "carla"):
        user = make_user(name)
        grant(user, ASSESSOR, faculty)
        person = Person.objects.create(person_type="teacher", first_name=name, last_name="X")
        link_account(person, user)
        Participant.objects.create(process=process, person=person, role="evaluator")
        CommitteeMembership.objects.create(
            committee=committee, person=person, start_date=datetime.date(2020, 1, 1)
        )
        people[name] = (user, person)
    return {
        "process": process,
        "reqs": reqs,
        "coord": coordinator,
        "people": people,
        "committee": committee,
    }


def _assess(s: dict[str, Any], who: str, value: str, req: int = 0) -> Any:
    user = s["people"][who][0]
    a = js.save_assessment(
        requirement_id=s["reqs"][req].pk,
        data={"value": Decimal(value), "argument": f"Argumento de {who}"},
        actor=user,
    )
    return js.submit_assessment(assessment_id=a.pk, actor=user)


def test_assessment_needs_argument_and_valid_level(setup: dict[str, Any]) -> None:
    ana = setup["people"]["ana"][0]
    a = js.save_assessment(requirement_id=setup["reqs"][0].pk, data={"value": None}, actor=ana)
    with pytest.raises(ValidationError):
        js.submit_assessment(assessment_id=a.pk, actor=ana)
    with pytest.raises(ValidationError):  # 4 is not a level of the scale
        js.save_assessment(
            requirement_id=setup["reqs"][0].pk, data={"value": Decimal("4")}, actor=ana
        )


def test_submission_is_versioned_and_locked(setup: dict[str, Any]) -> None:
    ana = setup["people"]["ana"][0]
    a = _assess(setup, "ana", "3")
    assert a.status == AssessmentStatus.SUBMITTED and a.revision == 1
    with pytest.raises(ValidationError):
        js.save_assessment(
            requirement_id=setup["reqs"][0].pk, data={"value": Decimal("5")}, actor=ana
        )
    js.request_assessment_revision(assessment_id=a.pk, notes="Más evidencia", actor=setup["coord"])
    js.save_assessment(requirement_id=setup["reqs"][0].pk, data={"value": Decimal("5")}, actor=ana)
    a = js.submit_assessment(assessment_id=a.pk, actor=ana)
    assert a.revision == 2
    assert [r.data["value"] for r in a.revisions.all()] == ["3.00", "5.00"]


def test_only_assigned_assessors_once_assignments_exist(setup: dict[str, Any]) -> None:
    ana_person = setup["people"]["ana"][1]
    js.assign_assessor(
        process_id=setup["process"].pk,
        person_id=ana_person.pk,
        requirement_id=setup["reqs"][0].pk,
        actor=setup["coord"],
    )
    _assess(setup, "ana", "3")
    with pytest.raises(PermissionDenied):
        _assess(setup, "beto", "3")


def test_non_participant_cannot_assess(
    setup: dict[str, Any], make_user: Callable[..., User], grant: Callable[..., Any], faculty: Any
) -> None:
    # Holding the assessor role is not enough: the person must take part in the process.
    stranger = make_user("stranger")
    grant(stranger, ASSESSOR, faculty)
    with pytest.raises((ValidationError, PermissionDenied)):
        js.save_assessment(requirement_id=setup["reqs"][0].pk, data={}, actor=stranger)


def test_superuser_without_person_cannot_assess(setup: dict[str, Any], admin: User) -> None:
    # Only a superuser may have no person; assessing still needs one.
    with pytest.raises(ValidationError):
        js.save_assessment(requirement_id=setup["reqs"][0].pk, data={}, actor=admin)


def test_summary_informs_but_never_creates_a_judgment(setup: dict[str, Any]) -> None:
    for who, v in (("ana", "1"), ("beto", "5"), ("carla", "5")):
        _assess(setup, who, v)
    summary = js.assessment_summary(setup["reqs"][0])
    assert summary["submitted"] == 3 and summary["min"] == "1.00" and summary["max"] == "5.00"
    assert summary["median"] == "5.00"
    assert not AcademicJudgment.objects.exists()


def _deliberate(s: dict[str, Any], consensus: str = "majority", dissent: str = "Ana: 1") -> Any:
    d = js.open_deliberation(
        requirement_id=s["reqs"][0].pk, committee_id=s["committee"].pk, actor=s["coord"]
    )
    js.add_entry(
        deliberation_id=d.pk,
        kind="proposal",
        text="Proponemos Alto",
        proposed_value=Decimal("5"),
        actor=s["people"]["beto"][0],
    )
    js.add_entry(
        deliberation_id=d.pk, kind="dissent", text="Considero Bajo", actor=s["people"]["ana"][0]
    )
    return js.close_deliberation(
        deliberation_id=d.pk,
        consensus=consensus,
        conclusion="Se valora Alto",
        dissent_summary=dissent,
        actor=s["coord"],
    )


def test_deliberation_records_dissent_and_membership(
    setup: dict[str, Any], make_user: Callable[..., User], grant: Callable[..., Any], faculty: Any
) -> None:
    with pytest.raises(ValidationError):  # dissent recorded → not unanimous
        _deliberate(setup, consensus="unanimous", dissent="")
    d = setup["reqs"][0].deliberations.get()
    assert d.status == "open"
    outsider = make_user("outsider")
    grant(outsider, ASSESSOR, faculty)
    person = Person.objects.create(person_type="teacher", first_name="O", last_name="X")
    link_account(person, outsider)
    with pytest.raises(PermissionDenied):
        js.add_entry(deliberation_id=d.pk, kind="observation", text="Hola", actor=outsider)
    js.close_deliberation(
        deliberation_id=d.pk,
        consensus="majority",
        conclusion="Alto",
        dissent_summary="Ana considera Bajo",
        actor=setup["coord"],
    )
    with pytest.raises(ValidationError):
        js.add_entry(
            deliberation_id=d.pk, kind="observation", text="Tarde", actor=setup["people"]["ana"][0]
        )


def test_judgment_lifecycle_immutability_and_correction(setup: dict[str, Any]) -> None:
    coord, req = setup["coord"], setup["reqs"][0]
    j = js.save_judgment(requirement_id=req.pk, data={"value": Decimal("5")}, actor=coord)
    with pytest.raises(ValidationError):  # no justification, no deliberation
        js.submit_judgment(judgment_id=j.pk, actor=coord)
    d = _deliberate(setup)
    j = js.save_judgment(
        requirement_id=req.pk,
        data={"justification": "Evidencia suficiente", "deliberation": d},
        actor=coord,
    )
    js.submit_judgment(judgment_id=j.pk, actor=coord)
    j = js.approve_judgment(judgment_id=j.pk, actor=coord)
    assert j.status == JudgmentStatus.APPROVED and j.decided_on == timezone.localdate()
    j.justification = "Cambio silencioso"
    with pytest.raises(ValidationError):
        j.save()
    with pytest.raises(ValidationError):
        js.correct_judgment(judgment_id=j.pk, reason="", actor=coord)
    c = js.correct_judgment(judgment_id=j.pk, reason="Error de transcripción", actor=coord)
    assert c.version == 2 and c.status == JudgmentStatus.DRAFT
    j.refresh_from_db()
    assert j.status == JudgmentStatus.APPROVED  # stays in force until the correction is approved
    js.save_judgment(requirement_id=req.pk, data={"value": Decimal("3")}, actor=coord)
    js.submit_judgment(judgment_id=c.pk, actor=coord)
    js.approve_judgment(judgment_id=c.pk, actor=coord)
    j.refresh_from_db()
    assert j.status == JudgmentStatus.SUPERSEDED and j.value == Decimal("5")


def test_review_is_blocked_until_required_judgments_are_approved(setup: dict[str, Any]) -> None:
    process, coord = setup["process"], setup["coord"]
    QualityProcess.objects.filter(pk=process.pk).update(status=ProcessStatus.CONSOLIDATION)
    Requirement.objects.filter(process=process).update(status="ready")
    Finding.objects.create(process=process, kind="strength", description="X", created_by=coord)
    with translation.override("en"), pytest.raises(ValidationError) as exc:
        services.transition(process_id=process.pk, to_status="review", actor=coord)
    assert "2 requirements still need" in str(exc.value)


def test_activation_takes_a_snapshot(setup: dict[str, Any]) -> None:
    process, coord = setup["process"], setup["coord"]
    Participant.objects.create(
        process=process, person=setup["people"]["ana"][1], role="coordinator"
    )
    QualityProcess.objects.filter(pk=process.pk).update(status=ProcessStatus.PLANNING)
    services.transition(process_id=process.pk, to_status="active", actor=coord)
    snap = ProcessSnapshot.objects.get(process=process)
    assert snap.moment == "activation"
    assert [lv["label"] for lv in snap.data["evaluation_model"]["levels"]] == [
        "Bajo",
        "Medio",
        "Alto",
    ]
    with pytest.raises(ValidationError):
        snap.save()


def test_api_assessors_do_not_see_each_other(
    setup: dict[str, Any], client_for: Callable[[User | None], APIClient]
) -> None:
    _assess(setup, "ana", "3")
    _assess(setup, "beto", "5")
    ana = client_for(setup["people"]["ana"][0])
    rows = ana.get("/api/v1/quality/assessments/").json()["results"]
    assert len(rows) == 1
    summary = ana.get(f"/api/v1/quality/assessments/summary/?requirement={setup['reqs'][0].pk}")
    assert summary.status_code == 403
    coord = client_for(setup["coord"])
    assert len(coord.get("/api/v1/quality/assessments/").json()["results"]) == 2
    res = coord.get(f"/api/v1/quality/assessments/summary/?requirement={setup['reqs'][0].pk}")
    assert res.status_code == 200 and res.json()["submitted"] == 2


def test_api_assessor_cannot_approve_or_edit_others(
    setup: dict[str, Any], client_for: Callable[[User | None], APIClient]
) -> None:
    a = _assess(setup, "ana", "3")
    beto = client_for(setup["people"]["beto"][0])
    assert beto.patch(f"/api/v1/quality/assessments/{a.pk}/", {"argument": "x"}).status_code in (
        403,
        404,
    )
    d = _deliberate(setup)
    j = js.save_judgment(
        requirement_id=setup["reqs"][0].pk,
        data={"value": Decimal("5"), "justification": "J", "deliberation": d},
        actor=setup["coord"],
    )
    js.submit_judgment(judgment_id=j.pk, actor=setup["coord"])
    assert beto.post(f"/api/v1/quality/judgments/{j.pk}/approve/").status_code == 403


def test_api_outside_scope_is_denied(
    setup: dict[str, Any],
    make_user: Callable[..., User],
    grant: Callable[..., Any],
    other_faculty: OrganizationalUnit,
    client_for: Callable[[User | None], APIClient],
) -> None:
    outsider = make_user("other")
    grant(outsider, COORDINATOR, other_faculty)
    client = client_for(outsider)
    assert client.get("/api/v1/quality/judgments/").json()["count"] == 0
    res = client.post(
        "/api/v1/quality/deliberations/", {"requirement": setup["reqs"][0].pk}, format="json"
    )
    assert res.status_code == 403
