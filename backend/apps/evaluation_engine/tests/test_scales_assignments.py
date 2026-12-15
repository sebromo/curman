"""Discrete scale levels, qualitative result bands, evaluator assignments and progress."""

from collections.abc import Callable
from decimal import Decimal as D
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.evaluation_engine import selectors, services
from apps.evaluation_engine.models import (
    EvaluationCriterion,
    EvaluationModel,
    ResultBand,
    ScaleLevel,
)
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit
from common.immutability import LockedRecordError

pytestmark = pytest.mark.django_db
SCORER = ["evaluation_engine.change_evaluation", "evaluation_engine.view_evaluation"]


@pytest.fixture
def model() -> EvaluationModel:
    m = EvaluationModel.objects.create(code="m", name="Modelo")
    f1 = EvaluationCriterion.objects.create(model=m, code="F1", name="F1", weight=60)
    EvaluationCriterion.objects.create(model=m, code="F2", name="F2", weight=40)
    EvaluationCriterion.objects.create(model=m, parent=f1, code="C1", name="C1", weight=50)
    EvaluationCriterion.objects.create(model=m, parent=f1, code="C2", name="C2", weight=50)
    for value in (1, 2, 3, 4, 5):
        ScaleLevel.objects.create(model=m, value=value, label=f"Nivel {value}")
    ResultBand.objects.create(model=m, code="bajo", label="Bajo", min_value=1, max_value="2.99")
    ResultBand.objects.create(model=m, code="alto", label="Alto", min_value=3, max_value=5)
    return m


def crit(model: EvaluationModel, code: str) -> EvaluationCriterion:
    return EvaluationCriterion.objects.get(model=model, code=code)


@pytest.fixture
def evaluation(admin: User, model: EvaluationModel, faculty: OrganizationalUnit) -> Any:
    services.publish_model(model_id=model.pk, actor=admin)
    return services.start_evaluation(
        model_id=model.pk, name="E", period="2026-2", subject_unit_id=faculty.pk, actor=admin
    )


def score(evaluation: Any, model: EvaluationModel, code: str, value: Any, actor: User) -> Any:
    return services.record_score(
        evaluation_id=evaluation.pk,
        criterion_id=crit(model, code).pk,
        value=None if value is None else D(value),
        applicable=True,
        narrative="",
        actor=actor,
    )


def constraint_message(model: Any, name: str) -> str:
    constraint = next(c for c in model._meta.constraints if c.name == name)
    return str(constraint.violation_error_message)


class TestScale:
    def test_publish_rejects_levels_or_bands_outside_scale(
        self, admin: User, model: EvaluationModel
    ) -> None:
        ScaleLevel.objects.create(model=model, value=7, label="Fuera")
        ResultBand.objects.create(
            model=model, code="sobre", label="Sobre", min_value=6, max_value=8
        )
        with pytest.raises(ValidationError) as err:
            services.publish_model(model_id=model.pk, actor=admin)
        text = " ".join(err.value.messages)
        assert "7" in text
        assert "sobre" in text

    def test_overlapping_bands_are_refused_when_saved(self, model: EvaluationModel) -> None:
        # 3 is both the top of the new band and the bottom of "alto": ends are inclusive.
        with pytest.raises(ValidationError) as err:
            ResultBand.objects.create(
                model=model, code="medio", label="Medio", min_value=2, max_value=3
            )
        assert err.value.messages == [constraint_message(ResultBand, "eval_band_no_overlap")]
        # The gap between "bajo" (to 2.99) and "alto" (from 3) is free.
        ResultBand.objects.create(
            model=model, code="medio", label="Medio", min_value="2.995", max_value="2.999"
        )

    def test_database_refuses_overlapping_bands_without_validation(
        self, model: EvaluationModel
    ) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            ResultBand.objects.bulk_create(
                [ResultBand(model=model, code="medio", label="Medio", min_value=2, max_value=3)]
            )

    def test_levels_and_bands_are_frozen_after_publish(
        self, admin: User, model: EvaluationModel
    ) -> None:
        services.publish_model(model_id=model.pk, actor=admin)
        with pytest.raises(LockedRecordError):
            ScaleLevel.objects.create(model=model, value=D("2.5"), label="Medio")
        band = ResultBand.objects.get(model=model, code="alto")
        band.label = "Otro"
        with pytest.raises(LockedRecordError):
            band.save()

    def test_score_must_be_a_level_and_result_carries_band(
        self, admin: User, model: EvaluationModel, evaluation: Any
    ) -> None:
        with pytest.raises(ValidationError):
            score(evaluation, model, "C1", "3.5", admin)
        score(evaluation, model, "C1", 4, admin)
        score(evaluation, model, "C2", 4, admin)
        score(evaluation, model, "F2", 2, admin)
        result = services.calculate_result(evaluation_id=evaluation.pk, actor=admin)
        assert result.total == D("3.20")
        assert result.snapshot["band"] == {"code": "alto", "label": "Alto"}
        assert len(result.snapshot["levels"]) == 5

    def test_new_version_copies_levels_and_bands(self, admin: User, model: EvaluationModel) -> None:
        services.publish_model(model_id=model.pk, actor=admin)
        draft = services.new_model_version(model_id=model.pk, actor=admin)
        assert draft.levels.count() == 5
        assert set(draft.bands.values_list("code", flat=True)) == {"bajo", "alto"}


class TestAssignments:
    def test_only_assigned_evaluators_score_once_assignments_exist(
        self,
        admin: User,
        model: EvaluationModel,
        evaluation: Any,
        faculty: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        ana, luis = make_user("ana"), make_user("luis")
        grant(ana, SCORER, faculty)
        grant(luis, SCORER, faculty)
        score(evaluation, model, "C1", 3, luis)  # no assignments yet: unit permission suffices
        services.assign_evaluator(
            evaluation_id=evaluation.pk,
            evaluator_id=ana.pk,
            criterion_id=crit(model, "F1").pk,
            actor=admin,
        )
        score(evaluation, model, "C2", 4, ana)  # F1 assignment covers its child C2
        with pytest.raises(ValidationError):
            score(evaluation, model, "F2", 4, ana)
        with pytest.raises(ValidationError):
            score(evaluation, model, "C1", 4, luis)
        with pytest.raises(ValidationError):  # duplicate active assignment
            services.assign_evaluator(
                evaluation_id=evaluation.pk,
                evaluator_id=ana.pk,
                criterion_id=crit(model, "F1").pk,
                actor=admin,
            )

    def test_assignee_needs_scoring_permission_and_assigner_needs_authority(
        self,
        admin: User,
        evaluation: Any,
        faculty: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        outsider = make_user("outsider")
        with pytest.raises(ValidationError):
            services.assign_evaluator(
                evaluation_id=evaluation.pk,
                evaluator_id=outsider.pk,
                criterion_id=None,
                actor=admin,
            )
        scorer = make_user("scorer")
        grant(scorer, SCORER, faculty)
        from django.core.exceptions import PermissionDenied

        with pytest.raises(PermissionDenied):
            services.assign_evaluator(
                evaluation_id=evaluation.pk, evaluator_id=scorer.pk, criterion_id=None, actor=scorer
            )

    def test_ending_an_assignment_keeps_the_record(
        self,
        admin: User,
        evaluation: Any,
        faculty: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        ana = make_user("ana")
        grant(ana, SCORER, faculty)
        a = services.assign_evaluator(
            evaluation_id=evaluation.pk, evaluator_id=ana.pk, criterion_id=None, actor=admin
        )
        services.end_assignment(assignment_id=a.pk, actor=admin)
        a.refresh_from_db()
        assert not a.is_active
        assert a.ended_at is not None
        # A new assignment is possible once the previous one ended.
        services.assign_evaluator(
            evaluation_id=evaluation.pk, evaluator_id=ana.pk, criterion_id=None, actor=admin
        )


class TestProgressAndApi:
    def test_progress(self, admin: User, model: EvaluationModel, evaluation: Any) -> None:
        score(evaluation, model, "C1", 4, admin)
        services.record_score(
            evaluation_id=evaluation.pk,
            criterion_id=crit(model, "F2").pk,
            value=None,
            applicable=False,
            narrative="",
            actor=admin,
        )
        p = selectors.progress(evaluation)
        assert p["leaf_count"] == 3
        assert (p["scored"], p["not_applicable"], p["missing"]) == (1, 1, ["C2"])
        assert p["percent"] == 66.7
        assert p["by_evaluator"] == [{"evaluator": "admin", "count": 2}]

    def test_api_endpoints(
        self,
        admin: User,
        model: EvaluationModel,
        evaluation: Any,
        faculty: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        client_for: Callable[..., Any],
    ) -> None:
        c = client_for(admin)
        assert len(c.get(f"/api/v1/evaluation/levels/?model={model.pk}").json()["results"]) == 5
        assert (
            c.get(f"/api/v1/evaluation/evaluations/{evaluation.pk}/progress/").json()["leaf_count"]
            == 3
        )
        ana = make_user("ana")
        grant(ana, SCORER, faculty)
        r = c.post(
            "/api/v1/evaluation/assignments/",
            {"evaluation": evaluation.pk, "evaluator": ana.pk, "criterion": None},
            format="json",
        )
        assert r.status_code == 201, r.json()
        assert r.json()["evaluator_username"] == "ana"
        assert c.post(f"/api/v1/evaluation/assignments/{r.json()['id']}/end/").status_code == 200
        # A scorer without assignment authority cannot assign directly through the API.
        assert (
            client_for(ana)
            .post(
                "/api/v1/evaluation/assignments/",
                {"evaluation": evaluation.pk, "evaluator": ana.pk},
                format="json",
            )
            .status_code
            == 403
        )
