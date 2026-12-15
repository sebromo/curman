import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.curriculum import services
from apps.curriculum.models import AcademicProgram, Course, CurriculumVersion
from apps.identity.models import User
from apps.learning_outcomes import selectors
from apps.learning_outcomes.models import ContributionLevel, LearningOutcome, OutcomeMapping
from apps.organization.models import OrganizationalUnit

pytestmark = pytest.mark.django_db


@pytest.fixture
def program(faculty: OrganizationalUnit) -> AcademicProgram:
    return AcademicProgram.objects.create(
        code="ING", name="Ingeniería", level="undergraduate", modality="on_site", unit=faculty
    )


@pytest.fixture
def draft(program: AcademicProgram) -> CurriculumVersion:
    v = CurriculumVersion.objects.create(
        program=program, label="2026", effective_from=datetime.date(2026, 1, 1)
    )
    c1 = Course.objects.create(version=v, code="MAT1", name="Cálculo", credits=3, term=1)
    c2 = Course.objects.create(version=v, code="MAT2", name="Álgebra", credits=3, term=2)
    c2.prerequisites.add(c1)
    return v


class TestCurriculumVersions:
    def test_publish_makes_the_version_immutable(
        self, admin: User, draft: CurriculumVersion
    ) -> None:
        services.publish_version(version_id=draft.pk, actor=admin)
        draft.refresh_from_db()
        draft.description = "changed"
        with pytest.raises(ValidationError):
            draft.save()
        course = draft.courses.get(code="MAT1")
        course.credits = 9
        with pytest.raises(ValidationError):
            course.save()
        with pytest.raises(ValidationError):
            course.delete()
        with pytest.raises(ValidationError):
            Course.objects.create(version=draft, code="NEW", name="x")

    def test_publish_rules(
        self,
        admin: User,
        program: AcademicProgram,
        draft: CurriculumVersion,
        make_user: Callable[..., User],
    ) -> None:
        with pytest.raises((PermissionDenied, ValidationError)):
            services.publish_version(version_id=draft.pk, actor=make_user("nobody"))
        empty = CurriculumVersion.objects.create(
            program=program, label="empty", effective_from=datetime.date.today()
        )
        with pytest.raises(ValidationError):
            services.publish_version(version_id=empty.pk, actor=admin)
        undated = CurriculumVersion.objects.create(program=program, label="undated")
        with pytest.raises(ValidationError):
            services.publish_version(version_id=undated.pk, actor=admin)

    def test_new_draft_copies_and_supersedes_on_publication(
        self, admin: User, draft: CurriculumVersion
    ) -> None:
        services.publish_version(version_id=draft.pk, actor=admin)
        new = services.new_draft_from(version_id=draft.pk, label="2027", actor=admin)
        assert new.courses.count() == 2
        assert new.courses.get(code="MAT2").prerequisites.get().version == new
        new.effective_from = datetime.date(2027, 1, 1)
        new.save()
        Course.objects.filter(version=new, code="MAT2").update(credits=4)
        Course.objects.create(version=new, code="FIS1", name="Física", credits=3)
        services.publish_version(version_id=new.pk, actor=admin)
        draft.refresh_from_db()
        assert draft.status == "superseded"
        diff = services.compare_versions(draft, new)
        assert diff["added"] == ["FIS1"] and diff["removed"] == []
        assert diff["changed"][0]["code"] == "MAT2" and diff["credits"] == [6, 10]

    def test_database_requires_publication_data(self, draft: CurriculumVersion) -> None:
        from django.db import IntegrityError, transaction

        with pytest.raises(IntegrityError), transaction.atomic():
            CurriculumVersion.objects.filter(pk=draft.pk).update(status="published")


class TestLearningOutcomes:
    @pytest.fixture
    def outcomes(self, draft: CurriculumVersion) -> dict[str, LearningOutcome]:
        mat1 = draft.courses.get(code="MAT1")
        return {
            "PO1": LearningOutcome.objects.create(
                curriculum_version=draft, scope="program", code="PO1", description="a"
            ),
            "PO2": LearningOutcome.objects.create(
                curriculum_version=draft, scope="program", code="PO2", description="b"
            ),
            "CO1": LearningOutcome.objects.create(
                curriculum_version=draft, scope="course", code="CO1", description="c", course=mat1
            ),
            "CO2": LearningOutcome.objects.create(
                curriculum_version=draft, scope="course", code="CO2", description="d", course=mat1
            ),
        }

    def test_mapping_rules(self, outcomes: dict[str, LearningOutcome]) -> None:
        level = ContributionLevel.objects.create(code="high", name="Alto", value=3)
        OutcomeMapping.objects.create(
            course_outcome=outcomes["CO1"], program_outcome=outcomes["PO1"], level=level
        )
        with pytest.raises(ValidationError):
            OutcomeMapping.objects.create(
                course_outcome=outcomes["PO2"], program_outcome=outcomes["PO1"], level=level
            )
        with pytest.raises(ValidationError):
            OutcomeMapping.objects.create(
                course_outcome=outcomes["CO1"], program_outcome=outcomes["CO2"], level=level
            )

    def test_outcome_course_consistency(
        self, draft: CurriculumVersion, program: AcademicProgram, admin: User
    ) -> None:
        from django.db import IntegrityError, transaction

        with pytest.raises(IntegrityError), transaction.atomic():
            LearningOutcome.objects.create(
                curriculum_version=draft, scope="course", code="BAD", description="x"
            )
        other = CurriculumVersion.objects.create(program=program, label="other")
        foreign = Course.objects.create(version=other, code="X", name="X")
        with pytest.raises(ValidationError):
            LearningOutcome.objects.create(
                curriculum_version=draft, scope="course", code="F", description="x", course=foreign
            )

    def test_coverage_reports_gaps(
        self, draft: CurriculumVersion, outcomes: dict[str, LearningOutcome]
    ) -> None:
        level = ContributionLevel.objects.create(code="high", name="Alto", value=3)
        OutcomeMapping.objects.create(
            course_outcome=outcomes["CO1"], program_outcome=outcomes["PO1"], level=level
        )
        report = selectors.coverage(draft.pk)
        assert report["matrix"] == {"PO1": {"CO1": "high"}}
        assert report["unmapped_program_outcomes"] == ["PO2"] and report[
            "unmapped_course_outcomes"
        ] == ["CO2"]
        assert report["courses_without_outcomes"] == ["MAT2"]
        assert report["single_support_program_outcomes"] == ["PO1"]
        assert report["totals"] == {
            "program_outcomes": 2,
            "course_outcomes": 2,
            "mappings": 1,
            "units": 0,
            "indicators": 0,
            "contents": 0,
        }

    def test_coverage_api_is_scoped(
        self,
        client_for: Callable[..., Any],
        draft: CurriculumVersion,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        other_faculty: OrganizationalUnit,
        faculty: OrganizationalUnit,
    ) -> None:
        url = f"/api/v1/learning-outcomes/outcomes/coverage/?curriculum_version={draft.pk}"
        outsider = make_user("outsider")
        grant(outsider, ["learning_outcomes.view_learningoutcome"], other_faculty)
        assert client_for(outsider).get(url).status_code == 403
        insider = make_user("insider")
        grant(insider, ["learning_outcomes.view_learningoutcome"], faculty)
        assert client_for(insider).get(url).status_code == 200
        assert (
            client_for(insider).get("/api/v1/learning-outcomes/outcomes/coverage/").status_code
            == 400
        )

    def test_program_api_scope(
        self,
        client_for: Callable[..., Any],
        program: AcademicProgram,
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        other_faculty: OrganizationalUnit,
    ) -> None:
        user = make_user("other")
        grant(user, ["curriculum.view_academicprogram"], other_faculty)
        assert client_for(user).get("/api/v1/curriculum/programs/").json()["count"] == 0
        assert client_for(user).get(f"/api/v1/curriculum/programs/{program.pk}/").status_code == 404
