from collections.abc import Callable
from decimal import Decimal as D
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.evaluation_engine import calculation as calc
from apps.evaluation_engine import services
from apps.evaluation_engine.models import (
    Evaluation,
    EvaluationCriterion,
    EvaluationModel,
    EvaluationResult,
)
from apps.identity.models import User
from apps.organization.models import OrganizationalUnit

C = calc.CriterionInput
S = calc.ScoreInput


def run(criteria: list[Any], scores: dict[int, Any], policy: str = "ignore") -> Any:
    return calc.calculate(
        criteria=criteria, scores=scores, scale_min=D(1), scale_max=D(5), missing_policy=policy
    )


class TestCalculation:
    tree = [
        C(1, None, "F1", "F1", D(60)),
        C(2, None, "F2", "F2", D(40)),
        C(3, 1, "C1", "C1", D(50)),
        C(4, 1, "C2", "C2", D(50)),
    ]

    def test_hierarchical_weighted_average(self) -> None:
        out = run(self.tree, {3: S(D(4)), 4: S(D(2)), 2: S(D(5))})
        # F1 = (4+2)/2 = 3 ; total = (3*60 + 5*40) / 100 = 3.8
        assert out.total == D("3.8")
        assert out.nodes[1].value == D(3)

    def test_not_applicable_redistributes_weight(self) -> None:
        out = run(self.tree, {3: S(D(4)), 4: S(None, applicable=False), 2: S(D(2))})
        assert out.nodes[1].value == D(4)
        assert out.total == D("3.2")

    def test_missing_policies(self) -> None:
        scores = {3: S(D(4)), 2: S(D(5))}
        assert run(self.tree, scores, "ignore").total == D("4.4")  # missing C2 ignored
        assert run(self.tree, scores, "zero").nodes[4].value == D(1)  # scale minimum, not zero
        with pytest.raises(calc.MissingScoresError) as err:
            run(self.tree, scores, "error")
        assert err.value.codes == ["C2"]

    def test_out_of_range_and_empty(self) -> None:
        with pytest.raises(calc.ScoreOutOfRangeError):
            run(self.tree, {3: S(D(9)), 4: S(D(1)), 2: S(D(1))})
        assert run(self.tree, {}).total is None

    def test_rounding_is_half_up_and_presentation_only(self) -> None:
        assert calc.quantize(D("2.345"), 2) == D("2.35")
        assert calc.quantize(D("2.5"), 0) == D("3")


@pytest.fixture
def model(admin: User) -> EvaluationModel:
    m = EvaluationModel.objects.create(code="m", name="Modelo")
    f1 = EvaluationCriterion.objects.create(model=m, code="F1", name="F1", weight=60)
    f2 = EvaluationCriterion.objects.create(model=m, code="F2", name="F2", weight=40)
    EvaluationCriterion.objects.create(model=m, parent=f1, code="C1", name="C1", weight=50)
    EvaluationCriterion.objects.create(model=m, parent=f1, code="C2", name="C2", weight=50)
    assert f2
    return m


pytestmark = pytest.mark.django_db


def leaf(model: EvaluationModel, code: str) -> EvaluationCriterion:
    return model.criteria.get(code=code)


class TestModelGovernance:
    def test_publication_validates_weights(self, admin: User, model: EvaluationModel) -> None:
        EvaluationCriterion.objects.create(model=model, code="F3", name="F3", weight=10)
        with pytest.raises(ValidationError):
            services.publish_model(model_id=model.pk, actor=admin)

    def test_published_models_are_immutable(self, admin: User, model: EvaluationModel) -> None:
        services.publish_model(model_id=model.pk, actor=admin)
        model.refresh_from_db()
        model.name = "changed"
        with pytest.raises(ValidationError):
            model.save()
        criterion = leaf(model, "C1")
        criterion.weight = D(10)
        with pytest.raises(ValidationError):
            criterion.save()
        with pytest.raises(ValidationError):
            criterion.delete()

    def test_new_version_copies_structure_into_an_editable_draft(
        self, admin: User, model: EvaluationModel
    ) -> None:
        services.publish_model(model_id=model.pk, actor=admin)
        draft = services.new_model_version(model_id=model.pk, actor=admin)
        assert draft.version == 2 and draft.status == "draft"
        assert draft.criteria.count() == 4
        assert draft.criteria.get(code="C1").parent.code == "F1"  # type: ignore[union-attr]
        leaf(draft, "C1").save()  # editable

    def test_publish_requires_permission(
        self, make_user: Callable[..., User], model: EvaluationModel
    ) -> None:
        with pytest.raises((PermissionDenied, ValidationError)):
            services.publish_model(model_id=model.pk, actor=make_user("nobody"))


@pytest.fixture
def evaluation(admin: User, model: EvaluationModel, faculty: OrganizationalUnit) -> Evaluation:
    services.publish_model(model_id=model.pk, actor=admin)
    return services.start_evaluation(
        model_id=model.pk,
        name="Autoevaluación",
        period="2026-1",
        subject_unit_id=faculty.pk,
        actor=admin,
    )


def score(
    ev: Evaluation, code: str, value: str | None, admin: User, applicable: bool = True
) -> None:
    services.record_score(
        evaluation_id=ev.pk,
        criterion_id=leaf(ev.model, code).pk,
        value=None if value is None else D(value),
        applicable=applicable,
        narrative="",
        actor=admin,
    )


class TestEvaluationLifecycle:
    def test_unpublished_models_cannot_be_used(
        self, admin: User, faculty: OrganizationalUnit
    ) -> None:
        draft = EvaluationModel.objects.create(code="d", name="d")
        with pytest.raises(ValidationError):
            services.start_evaluation(
                model_id=draft.pk, name="x", period="", subject_unit_id=faculty.pk, actor=admin
            )

    def test_scoring_rules(self, admin: User, evaluation: Evaluation) -> None:
        with pytest.raises(ValidationError):
            score(evaluation, "F1", "3", admin)  # not a leaf
        with pytest.raises(ValidationError):
            score(evaluation, "C1", "9", admin)  # out of scale
        score(evaluation, "C1", "4", admin)
        score(evaluation, "C1", "5", admin)  # update, not duplicate
        assert evaluation.scores.count() == 1

    def test_results_are_snapshots_and_reproducible(
        self, admin: User, evaluation: Evaluation
    ) -> None:
        score(evaluation, "C1", "4", admin)
        score(evaluation, "C2", "2", admin)
        score(evaluation, "F2", "5", admin)
        first = services.calculate_result(evaluation_id=evaluation.pk, actor=admin)
        assert first.total == D("3.8000") and first.sequence == 1
        score(evaluation, "C2", "4", admin)  # later edit must not alter the stored result
        second = services.calculate_result(evaluation_id=evaluation.pk, actor=admin)
        first.refresh_from_db()
        assert first.total == D("3.8000") and second.total == D("4.4000") and second.sequence == 2
        assert first.snapshot["model"] == {
            "code": "m",
            "version": 1,
            "scale_min": "1.00",
            "scale_max": "5.00",
            "decimals": 2,
            "missing_policy": "ignore",
        }
        assert {c["code"]: c["weight"] for c in first.snapshot["criteria"]}["F1"] == "60.0000"
        with pytest.raises(ValidationError):
            first.save()
        with pytest.raises(ValidationError):
            first.delete()

    def test_closing_locks_scores_and_recalculation_is_controlled(
        self,
        admin: User,
        evaluation: Evaluation,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        for code, value in (("C1", "4"), ("C2", "2"), ("F2", "5")):
            score(evaluation, code, value, admin)
        final = services.close_evaluation(evaluation_id=evaluation.pk, actor=admin)
        assert final.is_final and final.total == D("3.8000")
        evaluation.refresh_from_db()
        assert evaluation.status == "closed"
        with pytest.raises(ValidationError):
            score(evaluation, "C1", "1", admin)
        with pytest.raises(ValidationError):
            services.close_evaluation(evaluation_id=evaluation.pk, actor=admin)
        with pytest.raises(ValidationError):
            services.calculate_result(evaluation_id=evaluation.pk, actor=admin)
        evaluator = make_user("evaluator")
        grant(evaluator, ["evaluation_engine.change_evaluation"])
        with pytest.raises((PermissionDenied, ValidationError)):
            services.calculate_result(
                evaluation_id=evaluation.pk, actor=evaluator, reason="because"
            )
        redo = services.calculate_result(
            evaluation_id=evaluation.pk, actor=admin, reason="audit correction"
        )
        assert (
            redo.sequence == 2
            and EvaluationResult.objects.filter(evaluation=evaluation).count() == 2
        )

    def test_error_policy_blocks_closing_incomplete_evaluations(
        self, admin: User, evaluation: Evaluation
    ) -> None:
        EvaluationModel.objects.filter(pk=evaluation.model_id).update(missing_policy="error")
        score(evaluation, "C1", "4", admin)
        with pytest.raises(ValidationError):
            services.close_evaluation(evaluation_id=evaluation.pk, actor=admin)
        evaluation.refresh_from_db()
        assert evaluation.status == "open"


class TestEvaluationApi:
    def test_scoring_is_scoped_by_the_evaluated_unit(
        self,
        client_for: Callable[..., Any],
        evaluation: Evaluation,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        other_faculty: OrganizationalUnit,
    ) -> None:
        user = make_user("evaluator")
        grant(
            user,
            ["evaluation_engine.view_evaluation", "evaluation_engine.change_evaluation"],
            other_faculty,
        )
        url = f"/api/v1/evaluation/evaluations/{evaluation.pk}/score/"
        body = {"criterion": leaf(evaluation.model, "C1").pk, "value": "4.00"}
        assert client_for(user).post(url, body, format="json").status_code == 404
        owner = make_user("owner")
        grant(
            owner,
            ["evaluation_engine.view_evaluation", "evaluation_engine.change_evaluation"],
            evaluation.subject_unit,
        )
        assert client_for(owner).post(url, body, format="json").status_code == 200
        calculate = client_for(owner).post(
            f"/api/v1/evaluation/evaluations/{evaluation.pk}/calculate/", {}, format="json"
        )
        assert calculate.status_code == 201 and calculate.json()["sequence"] == 1
        assert (
            client_for(owner)
            .post(f"/api/v1/evaluation/evaluations/{evaluation.pk}/close/")
            .status_code
            == 403
        )

    def test_model_endpoints_enforce_publish_permission(
        self,
        client_for: Callable[..., Any],
        model: EvaluationModel,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        admin: User,
    ) -> None:
        user = make_user("editor")
        grant(
            user,
            ["evaluation_engine.view_evaluationmodel", "evaluation_engine.change_evaluationmodel"],
        )
        assert (
            client_for(user).post(f"/api/v1/evaluation/models/{model.pk}/publish/").status_code
            == 403
        )
        assert (
            client_for(admin).post(f"/api/v1/evaluation/models/{model.pk}/publish/").status_code
            == 200
        )
        edit = client_for(user).patch(
            f"/api/v1/evaluation/models/{model.pk}/", {"name": "x"}, format="json"
        )
        assert edit.status_code == 400  # published models are immutable
