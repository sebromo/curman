"""Execution, deliverables and effectiveness are independent: finishing every action never makes
an objective effective; effectiveness needs measurements and an approved evaluation."""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.evidence import services as evidence
from apps.evidence.models import EvidenceItem
from apps.identity.models import User
from apps.improvement_plans import effectiveness as eff
from apps.improvement_plans import services
from apps.improvement_plans.models import ImprovementPlan
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db
TODAY = datetime.date.today()


@pytest.fixture
def setup(
    admin: User, faculty: OrganizationalUnit, make_user: Callable[..., User]
) -> dict[str, Any]:
    plan = ImprovementPlan.objects.create(
        title="Plan de deserción",
        responsible_unit=faculty,
        start_date=TODAY,
        end_date=TODAY + datetime.timedelta(days=200),
        created_by=admin,
    )
    objective = eff.add_objective(
        plan_id=plan.pk,
        data={
            "description": "Reducir la deserción del primer semestre",
            "direction": "decrease",
            "baseline_value": Decimal("18"),
            "target_value": Decimal("12"),
            "unit_of_measure": "%",
        },
        actor=admin,
    )
    action = services.add_action(
        plan_id=plan.pk,
        description="Tutorías",
        deadline=TODAY + datetime.timedelta(days=30),
        objective_id=objective.pk,
        expected_deliverable="Informe de tutorías",
        actor=admin,
    )
    services.activate_plan(plan_id=plan.pk, actor=admin)
    item = EvidenceItem.objects.create(name="Informe", responsible_unit=faculty, created_by=admin)
    version = evidence.add_version(
        item_id=item.pk, upload=SimpleUploadedFile("i.txt", b"hello"), notes="", actor=admin
    )
    evaluator = make_user("evaluator")
    return {
        "plan": plan,
        "objective": objective,
        "action": action,
        "version": version,
        "admin": admin,
        "evaluator": evaluator,
    }


def _execute(s: dict[str, Any]) -> None:
    admin = s["admin"]
    services.record_progress(action_id=s["action"].pk, progress=100, note="", actor=admin)
    evidence.link_evidence(
        version_id=s["version"].pk,
        target_type="improvement_plans.improvementaction",
        target_id=s["action"].pk,
        purpose="",
        actor=admin,
    )
    services.verify_action(action_id=s["action"].pk, actor=admin)


def test_quantitative_objective_needs_baseline_and_target(setup: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        eff.add_objective(
            plan_id=setup["plan"].pk,
            data={"description": "Sin meta", "direction": "increase"},
            actor=setup["admin"],
        )


def test_execution_does_not_imply_effectiveness(setup: dict[str, Any]) -> None:
    _execute(setup)
    dims = eff.plan_dimensions(setup["plan"])
    assert dims["execution"]["verified_percent"] == 100.0
    assert dims["deliverables"]["accepted"] == 0
    assert dims["effectiveness"]["evaluated"] == 0
    with pytest.raises(ValidationError):  # objective not evaluated, deliverable pending
        services.close_plan(plan_id=setup["plan"].pk, actor=setup["admin"])


def test_effectiveness_requires_measurement_and_independent_approval(
    setup: dict[str, Any], grant: Callable[..., Any], faculty: OrganizationalUnit
) -> None:
    admin, objective = setup["admin"], setup["objective"]
    evaluator = setup["evaluator"]
    grant(
        evaluator,
        [
            "improvement_plans.add_effectivenessevaluation",
            "improvement_plans.approve_effectivenessevaluation",
        ],
        faculty,
    )
    data = {
        "evaluated_on": TODAY,
        "methodology": "Comparación de cohortes",
        "analysis": "La deserción bajó a 14 %",
        "judgment": "partially_effective",
        "decision": "modify",
    }
    with pytest.raises(ValidationError):  # no follow-up measurement yet
        eff.evaluate(objective_id=objective.pk, data=data, actor=evaluator)
    eff.record_measurement(
        objective_id=objective.pk, measured_on=TODAY, value=Decimal("14"), actor=admin
    )
    row = eff.evaluate(objective_id=objective.pk, data=data, actor=evaluator)
    with pytest.raises(PermissionDenied):
        eff.approve_evaluation(evaluation_id=row.pk, actor=evaluator)
    eff.approve_evaluation(evaluation_id=row.pk, actor=admin)
    objective.refresh_from_db()
    assert objective.effectiveness == "partially_effective"
    detail = eff.plan_dimensions(setup["plan"])["effectiveness"]["objectives_detail"][0]
    assert detail["latest"] == "14.0000" and detail["target_reached"] is False
    row.analysis = "Otro"
    with pytest.raises(ValidationError):
        row.save()
    follow = eff.add_objective(
        plan_id=setup["plan"].pk,
        data={
            "description": "Reducir la deserción con mentorías",
            "direction": "decrease",
            "baseline_value": Decimal("14"),
            "target_value": Decimal("12"),
        },
        replaces_id=objective.pk,
        actor=admin,
    )
    assert follow.replaces == objective


def test_deliverable_review_and_plan_closure(setup: dict[str, Any]) -> None:
    admin = setup["admin"]
    _execute(setup)
    eff.submit_deliverable(
        action_id=setup["action"].pk, version_id=setup["version"].pk, actor=admin
    )
    with pytest.raises(ValidationError):
        eff.review_deliverable(action_id=setup["action"].pk, accept=False, actor=admin)
    eff.review_deliverable(action_id=setup["action"].pk, accept=True, actor=admin)
    eff.record_measurement(
        objective_id=setup["objective"].pk, measured_on=TODAY, value=Decimal("11"), actor=admin
    )
    row = eff.evaluate(
        objective_id=setup["objective"].pk,
        data={
            "evaluated_on": TODAY,
            "methodology": "M",
            "analysis": "A",
            "judgment": "effective",
            "decision": "close",
        },
        actor=admin,
    )
    eff.approve_evaluation(evaluation_id=row.pk, actor=admin)  # superuser
    plan = services.close_plan(plan_id=setup["plan"].pk, actor=admin)
    assert plan.status == "closed"


def test_measurements_are_append_only_and_baseline_freezes(setup: dict[str, Any]) -> None:
    admin = setup["admin"]
    m = eff.record_measurement(
        objective_id=setup["objective"].pk, measured_on=TODAY, value=Decimal("15"), actor=admin
    )
    with pytest.raises(ValidationError):
        m.save()
    with pytest.raises(ValidationError):
        eff.update_objective(
            objective_id=setup["objective"].pk,
            data={"baseline_value": Decimal("20")},
            actor=admin,
        )


def test_dimensions_api(
    setup: dict[str, Any], client_for: Callable[[User | None], APIClient]
) -> None:
    res = client_for(setup["admin"]).get(
        f"/api/v1/improvement-plans/plans/{setup['plan'].pk}/dimensions/"
    )
    assert res.status_code == 200
    assert set(res.json()) == {"execution", "deliverables", "effectiveness"}
