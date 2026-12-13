import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.evidence import services as evidence
from apps.evidence.models import EvidenceItem
from apps.identity.models import User
from apps.improvement_plans import selectors, services
from apps.improvement_plans.models import ImprovementAction, ImprovementPlan
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db
TODAY = datetime.date.today()


@pytest.fixture
def plan(admin: User, faculty: OrganizationalUnit) -> ImprovementPlan:
    p = ImprovementPlan.objects.create(
        title="Plan",
        responsible_unit=faculty,
        start_date=TODAY,
        end_date=TODAY + datetime.timedelta(days=90),
        created_by=admin,
    )
    ImprovementAction.objects.create(
        plan=p, description="Acción 1", deadline=TODAY + datetime.timedelta(days=30)
    )
    return p


@pytest.fixture
def action(plan: ImprovementPlan, admin: User) -> ImprovementAction:
    services.activate_plan(plan_id=plan.pk, actor=admin)
    return plan.actions.get()


def evidence_for(admin: User, faculty: OrganizationalUnit, target: ImprovementAction) -> None:
    item = EvidenceItem.objects.create(name="E", responsible_unit=faculty, created_by=admin)
    version = evidence.add_version(
        item_id=item.pk, upload=SimpleUploadedFile("e.txt", b"hello"), notes="", actor=admin
    )
    evidence.link_evidence(
        version_id=version.pk,
        target_type="improvement_plans.improvementaction",
        target_id=target.pk,
        purpose="",
        actor=admin,
    )


class TestLifecycle:
    def test_plan_needs_actions_to_activate(self, admin: User, faculty: OrganizationalUnit) -> None:
        empty = ImprovementPlan.objects.create(
            title="E", responsible_unit=faculty, start_date=TODAY, end_date=TODAY, created_by=admin
        )
        with pytest.raises(ValidationError):
            services.activate_plan(plan_id=empty.pk, actor=admin)

    def test_progress_updates_status_and_keeps_history(
        self, admin: User, action: ImprovementAction
    ) -> None:
        a = services.record_progress(action_id=action.pk, progress=40, note="started", actor=admin)
        assert a.status == "in_progress"
        a = services.record_progress(action_id=action.pk, progress=100, note="done", actor=admin)
        assert a.status == "completed"  # not verified merely by reaching 100%
        assert action.history.count() == 2
        with pytest.raises(ValidationError):
            services.record_progress(action_id=action.pk, progress=101, note="", actor=admin)

    def test_progress_requires_an_active_plan(self, admin: User, plan: ImprovementPlan) -> None:
        with pytest.raises(ValidationError):
            services.record_progress(
                action_id=plan.actions.get().pk, progress=10, note="", actor=admin
            )

    def test_verification_needs_permission_and_linked_evidence(
        self,
        admin: User,
        action: ImprovementAction,
        faculty: OrganizationalUnit,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
    ) -> None:
        services.record_progress(action_id=action.pk, progress=100, note="", actor=admin)
        with pytest.raises(ValidationError):
            services.verify_action(action_id=action.pk, actor=admin)
        evidence_for(admin, faculty, action)
        plain = make_user("plain")
        grant(plain, ["improvement_plans.change_improvementaction"])
        with pytest.raises((PermissionDenied, ValidationError)):
            services.verify_action(action_id=action.pk, actor=plain)
        done = services.verify_action(action_id=action.pk, actor=admin)
        assert done.status == "verified" and done.verified_by == admin

    def test_plans_without_verification_requirement_finish_directly(
        self, admin: User, action: ImprovementAction
    ) -> None:
        ImprovementPlan.objects.filter(pk=action.plan_id).update(verification_required=False)
        assert (
            services.record_progress(action_id=action.pk, progress=100, note="", actor=admin).status
            == "verified"
        )

    def test_plan_closes_only_when_all_actions_are_final(
        self, admin: User, action: ImprovementAction, faculty: OrganizationalUnit
    ) -> None:
        with pytest.raises(ValidationError):
            services.close_plan(plan_id=action.plan_id, actor=admin)
        services.record_progress(action_id=action.pk, progress=100, note="", actor=admin)
        evidence_for(admin, faculty, action)
        services.verify_action(action_id=action.pk, actor=admin)
        assert services.close_plan(plan_id=action.plan_id, actor=admin).status == "closed"
        with pytest.raises(ValidationError):
            services.record_progress(action_id=action.pk, progress=50, note="", actor=admin)

    def test_database_rejects_invalid_progress_and_dates(self, plan: ImprovementPlan) -> None:
        from django.db import IntegrityError, transaction

        with pytest.raises(IntegrityError), transaction.atomic():
            ImprovementAction.objects.filter(plan=plan).update(progress=150)
        with pytest.raises(IntegrityError), transaction.atomic():
            ImprovementPlan.objects.filter(pk=plan.pk).update(
                end_date=TODAY - datetime.timedelta(days=5)
            )


class TestFollowUp:
    def test_overdue_and_summary(self, admin: User, plan: ImprovementPlan) -> None:
        ImprovementAction.objects.create(
            plan=plan, description="Late", deadline=TODAY - datetime.timedelta(days=3)
        )
        ImprovementAction.objects.create(
            plan=plan,
            description="Cancelled late",
            deadline=TODAY - datetime.timedelta(days=9),
            status="cancelled",
        )
        actions = ImprovementAction.objects.all()
        assert [a.description for a in selectors.overdue(actions)] == ["Late"]
        summary = selectors.summary(actions)
        assert summary["total"] == 3 and summary["overdue"] == 1
        assert selectors.by_unit(actions)[0]["overdue"] == 1

    def test_summary_endpoint_matches_its_schema(
        self, client_for: Callable[..., Any], admin: User, plan: ImprovementPlan
    ) -> None:
        body = client_for(admin).get("/api/v1/improvement-plans/actions/summary/").json()
        # Exactly the fields of ActionSummarySerializer, which documents the response.
        assert set(body) == {"total", "by_status", "overdue", "completion_rate", "by_unit"}
        assert body["by_status"] == {"pending": 1}
        assert body["by_unit"] == [
            {"unit": plan.responsible_unit.name, "total": 1, "verified": 0, "overdue": 0}
        ]

    def test_api_is_scoped_by_responsible_unit(
        self,
        client_for: Callable[..., Any],
        plan: ImprovementPlan,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        other_faculty: OrganizationalUnit,
        faculty: OrganizationalUnit,
    ) -> None:
        outsider = make_user("outsider")
        grant(
            outsider,
            [
                "improvement_plans.view_improvementplan",
                "improvement_plans.view_improvementaction",
                "improvement_plans.add_improvementaction",
            ],
            other_faculty,
        )
        assert client_for(outsider).get("/api/v1/improvement-plans/plans/").json()["count"] == 0
        assert (
            client_for(outsider).get("/api/v1/improvement-plans/actions/summary/").json()["total"]
            == 0
        )
        create = client_for(outsider).post(
            "/api/v1/improvement-plans/actions/",
            {"plan": plan.pk, "description": "x", "deadline": str(TODAY)},
            format="json",
        )
        assert create.status_code == 403
        insider = make_user("insider")
        grant(
            insider,
            ["improvement_plans.view_improvementplan", "improvement_plans.view_improvementaction"],
            faculty,
        )
        assert client_for(insider).get("/api/v1/improvement-plans/plans/").json()["count"] == 1
        assert (
            client_for(insider)
            .get("/api/v1/improvement-plans/actions/?overdue=true")
            .json()["count"]
            == 0
        )

    def test_progress_endpoint(
        self, client_for: Callable[..., Any], admin: User, action: ImprovementAction
    ) -> None:
        response = client_for(admin).post(
            f"/api/v1/improvement-plans/actions/{action.pk}/progress/",
            {"progress": 50, "note": "half"},
            format="json",
        )
        assert response.status_code == 200 and response.json()["status"] == "in_progress"
        assert (
            len(
                client_for(admin)
                .get(f"/api/v1/improvement-plans/actions/{action.pk}/history/")
                .json()
            )
            == 1
        )
        bad = client_for(admin).post(
            f"/api/v1/improvement-plans/actions/{action.pk}/progress/",
            {"progress": 500},
            format="json",
        )
        assert bad.status_code == 400
