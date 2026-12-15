"""Targets, assessments with counts, regulatory alignment, achievement, traceability, copying."""

import datetime
from collections.abc import Callable
from decimal import Decimal as D
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError

from apps.curriculum import services as curriculum
from apps.curriculum.models import AcademicProgram, Course, CurriculumVersion
from apps.evidence import services as evidence
from apps.evidence.models import EvidenceItem
from apps.identity.models import User
from apps.learning_outcomes import selectors, services
from apps.learning_outcomes.models import (
    ContributionLevel,
    LearningOutcome,
    OutcomeAlignment,
    OutcomeAssessment,
    OutcomeMapping,
)
from apps.organization.models import OrganizationalUnit
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    RegulatoryFramework,
)
from common.immutability import LockedRecordError

pytestmark = pytest.mark.django_db


@pytest.fixture
def node() -> FrameworkNode:
    framework = RegulatoryFramework.objects.create(code="cna-p", domain="cna", name="CNA")
    kind = FrameworkNodeType.objects.create(framework=framework, code="car", name="C", level=0)
    version = FrameworkVersion.objects.create(
        framework=framework, label="a01-2025", effective_from=datetime.date(2025, 5, 29)
    )
    return FrameworkNode.objects.create(version=version, node_type=kind, code="C17", name="Car 17")


@pytest.fixture
def design(faculty: OrganizationalUnit, node: FrameworkNode) -> dict[str, Any]:
    program = AcademicProgram.objects.create(
        code="ING", name="Ingeniería", level="undergraduate", modality="on_site", unit=faculty
    )
    v = CurriculumVersion.objects.create(
        program=program, label="2026", effective_from=datetime.date(2026, 1, 1)
    )
    c1 = Course.objects.create(version=v, code="MAT1", name="Cálculo", credits=3)
    c2 = Course.objects.create(version=v, code="PRG1", name="Programación", credits=3)
    high = ContributionLevel.objects.create(code="alto", name="Alto", value=3)
    low = ContributionLevel.objects.create(code="bajo", name="Bajo", value=1)
    po = LearningOutcome.objects.create(
        curriculum_version=v, scope="program", code="PO1", description="Resuelve", target=D(70)
    )
    co1 = LearningOutcome.objects.create(
        curriculum_version=v, scope="course", code="CO1", description="Deriva", course=c1
    )
    co2 = LearningOutcome.objects.create(
        curriculum_version=v, scope="course", code="CO2", description="Programa", course=c2
    )
    OutcomeMapping.objects.create(course_outcome=co1, program_outcome=po, level=high)
    OutcomeMapping.objects.create(course_outcome=co2, program_outcome=po, level=low)
    OutcomeAlignment.objects.create(outcome=po, framework_node=node, rationale="Pensamiento")
    return {"version": v, "po": po, "co1": co1, "co2": co2}


def assess(outcome: LearningOutcome, actor: User, period: str, result: Any, **counts: Any) -> Any:
    return services.record_assessment(
        outcome=outcome,
        period=period,
        method="Rúbrica",
        result=None if result is None else D(result),
        students_assessed=counts.get("assessed"),
        students_achieved=counts.get("achieved"),
        observations="",
        actor=actor,
    )


class TestAssessments:
    def test_counts_are_validated(self, admin: User, design: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            assess(design["co1"], admin, "2026-1", 80, assessed=10, achieved=11)
        with pytest.raises(ValidationError):
            assess(design["co1"], admin, "2026-1", None)
        with pytest.raises(IntegrityError):
            OutcomeAssessment.objects.create(
                outcome=design["co1"],
                period="x",
                method="m",
                students_achieved=3,
                assessed_by=admin,
            )

    def test_unauthorized_user_cannot_record(
        self, design: dict[str, Any], make_user: Callable[..., User]
    ) -> None:
        from django.core.exceptions import PermissionDenied

        with pytest.raises(PermissionDenied):
            assess(design["co1"], make_user("nobody"), "2026-1", 80)


class TestReports:
    def test_achievement_against_target_and_indicative_aggregation(
        self, admin: User, design: dict[str, Any]
    ) -> None:
        assess(design["po"], admin, "2025-2", 75)
        assess(design["po"], admin, "2026-1", 60, assessed=20, achieved=12)
        assess(design["co1"], admin, "2026-1", 80)
        assess(design["co2"], admin, "2026-1", 40)
        report = selectors.achievement(design["version"].pk)
        program = next(r for r in report["outcomes"] if r["code"] == "PO1")
        assert [h["period"] for h in program["history"]] == ["2025-2", "2026-1"]
        assert program["latest"]["achievement_rate"] == 60.0
        assert program["met"] is False  # 60 < target 70
        assert program["indicative_from_courses"] == "70.00"  # (80·3 + 40·1) / 4
        assert report["summary"]["below_target"] == ["PO1"]
        assert report["summary"]["without_target"] == ["CO1", "CO2"]

    def test_latest_assessment_uses_assessment_time_not_period_text(
        self, admin: User, design: dict[str, Any]
    ) -> None:
        program = design["po"]
        assess(program, admin, "2026-2", 40)
        assess(program, admin, "2026-10", 90)

        report = selectors.achievement(design["version"].pk)
        latest = next(row for row in report["outcomes"] if row["code"] == "PO1")["latest"]
        assert latest["period"] == "2026-10"
        assert latest["result"] == "90.00"

        chain = selectors.traceability(design["version"].pk)
        program_trace = next(row for row in chain if row["code"] == "PO1")
        assert program_trace["latest"]["period"] == "2026-10"
        assert program_trace["latest"]["result"] == "90.00"

    def test_traceability_chain(
        self, admin: User, design: dict[str, Any], faculty: OrganizationalUnit
    ) -> None:
        item = EvidenceItem.objects.create(
            name="Rúbricas", responsible_unit=faculty, created_by=admin
        )
        version = evidence.add_version(
            item_id=item.pk,
            upload=SimpleUploadedFile("r.pdf", b"%PDF-1.7\n1 0 obj\n%%EOF\n"),
            notes="",
            actor=admin,
        )
        evidence.link_evidence(
            version_id=version.pk,
            target_type="learning_outcomes.learningoutcome",
            target_id=design["co1"].pk,
            purpose="Rúbrica aplicada",
            actor=admin,
        )
        assess(design["co1"], admin, "2026-1", 80)
        chain = selectors.traceability(design["version"].pk)
        assert len(chain) == 1
        program = chain[0]
        assert program["alignments"][0]["node"] == "C17"
        assert [s["code"] for s in program["supporting"]] == ["CO1", "CO2"]
        co1 = program["supporting"][0]
        assert (co1["course"], co1["level"], co1["evidence"]) == ("MAT1", "Alto", 1)
        assert co1["latest"]["result"] == "80.00"

    def test_traceability_skips_inactive_learning_outcomes(self, design: dict[str, Any]) -> None:
        LearningOutcome.objects.filter(pk=design["co2"].pk).update(is_active=False)

        chain = selectors.traceability(design["version"].pk)

        program = next(row for row in chain if row["code"] == "PO1")
        assert [outcome["code"] for outcome in program["supporting"]] == ["CO1"]

    def test_api(self, admin: User, design: dict[str, Any], client_for: Callable[..., Any]) -> None:
        c = client_for(admin)
        v = design["version"].pk
        assert (
            c.get(
                f"/api/v1/learning-outcomes/outcomes/traceability/?curriculum_version={v}"
            ).status_code
            == 200
        )
        assert (
            c.get(
                f"/api/v1/learning-outcomes/outcomes/achievement/?curriculum_version={v}"
            ).status_code
            == 200
        )
        assert c.get("/api/v1/learning-outcomes/outcomes/achievement/").status_code == 400
        r = c.post(
            "/api/v1/learning-outcomes/assessments/",
            {
                "outcome": design["co1"].pk,
                "period": "2026-1",
                "method": "Prueba",
                "students_assessed": 10,
                "students_achieved": 7,
            },
            format="json",
        )
        assert r.status_code == 201, r.json()
        assert r.json()["assessed_by"] == admin.pk
        listed = c.get(f"/api/v1/learning-outcomes/assessments/?outcome__curriculum_version={v}")
        assert [a["id"] for a in listed.json()["results"]] == [r.json()["id"]]
        other = c.get("/api/v1/learning-outcomes/assessments/?outcome__curriculum_version=0")
        assert other.json()["count"] == 0
        trace = c.get(
            f"/api/v1/learning-outcomes/outcomes/traceability/?curriculum_version={v}"
        ).json()
        assert isinstance(trace, list) and trace[0]["code"] == "PO1"

    def test_reports_respect_unit_scope(
        self,
        design: dict[str, Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        make_unit: Callable[..., OrganizationalUnit],
        client_for: Callable[..., Any],
    ) -> None:
        other = make_unit("OTRA")
        user = make_user("other")
        grant(user, ["learning_outcomes.view_learningoutcome"], other)
        v = design["version"].pk
        assert (
            client_for(user)
            .get(f"/api/v1/learning-outcomes/outcomes/traceability/?curriculum_version={v}")
            .status_code
            == 403
        )


class TestVersioning:
    def test_alignment_frozen_after_publish_and_copied_to_new_draft(
        self, admin: User, design: dict[str, Any], node: FrameworkNode
    ) -> None:
        v = design["version"]
        curriculum.publish_version(version_id=v.pk, actor=admin)
        with pytest.raises(LockedRecordError):
            OutcomeAlignment.objects.create(outcome=design["co1"], framework_node=node)
        draft = curriculum.new_draft_from(version_id=v.pk, label="2027", actor=admin)
        Course.objects.filter(version=draft, code="PRG1").delete()
        summary = services.copy_outcomes(source_id=v.pk, target_id=draft.pk, actor=admin)
        assert summary == {
            "outcomes": 2,
            "mappings": 1,
            "alignments": 1,
            "units": 0,
            "indicators": 0,
            "contents": 0,
            "instruments": 0,
            "skipped": ["CO2"],
        }
        assert LearningOutcome.objects.get(curriculum_version=draft, code="PO1").target == D(70)
        with pytest.raises(ValidationError):  # never twice
            services.copy_outcomes(source_id=v.pk, target_id=draft.pk, actor=admin)
