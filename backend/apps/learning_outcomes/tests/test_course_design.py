"""Course design: learning units and their performance indicators, learning content, the
associations between them, the assessment set (instruments, criteria, mastery levels) and the
framework-neutral scopes that replaced the RAP/RAA kinds.
"""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.curriculum import services as curriculum
from apps.curriculum.models import AcademicProgram, Course, CurriculumVersion
from apps.identity.models import User
from apps.learning_outcomes import selectors, services
from apps.learning_outcomes.models import (
    AssessmentCriterion,
    AssessmentInstrument,
    AssessmentMethod,
    ContributionLevel,
    CriterionDescriptor,
    LearningContent,
    LearningOutcome,
    LearningUnit,
    MasteryLevel,
    MasteryScale,
    OutcomeMapping,
    PerformanceIndicator,
)
from apps.organization.models import OrganizationalUnit
from common.immutability import LockedRecordError

API = "/api/v1/learning-outcomes"


@pytest.fixture
def design(db: None, faculty: OrganizationalUnit) -> dict[str, Any]:
    program = AcademicProgram.objects.create(
        code="ING", name="Ingeniería", level="undergraduate", modality="on_site", unit=faculty
    )
    v = CurriculumVersion.objects.create(
        program=program, label="2026", effective_from=datetime.date(2026, 1, 1)
    )
    course = Course.objects.create(version=v, code="MAT1", name="Cálculo", credits=3)
    other = Course.objects.create(version=v, code="PRG1", name="Programación", credits=3)
    po = LearningOutcome.objects.create(
        curriculum_version=v, scope="program", code="PO1", description="Resuelve problemas"
    )
    co = LearningOutcome.objects.create(
        curriculum_version=v, scope="course", code="CO1", description="Deriva", course=course
    )
    level = ContributionLevel.objects.create(code="alto", name="Alto", value=3)
    OutcomeMapping.objects.create(course_outcome=co, program_outcome=po, level=level)
    unit = LearningUnit.objects.create(course=course, code="U1", name="Límites")
    unit.outcomes.add(co)
    content = LearningContent.objects.create(
        course=course, title="Definición de límite", dimension="knowledge"
    )
    indicator = PerformanceIndicator.objects.create(unit=unit, code="1.1", statement="Calcula")
    indicator.contents.add(content)
    scale = MasteryScale.objects.create(code="cuatro", name="Cuatro niveles")
    levels = [
        MasteryLevel.objects.create(scale=scale, name=name, order=i)
        for i, name in enumerate(["Inicial", "Básico", "Competente", "Destacado"], start=1)
    ]
    method = AssessmentMethod.objects.create(code="proyecto", name="Proyecto")
    instrument = AssessmentInstrument.objects.create(
        course=course,
        name="Rúbrica del proyecto",
        instrument_type="rubric",
        method=method,
        scale=scale,
    )
    criterion = AssessmentCriterion.objects.create(instrument=instrument, statement="Exactitud")
    criterion.indicators.add(indicator)
    CriterionDescriptor.objects.create(
        criterion=criterion, level=levels[2], description="Resultados correctos"
    )
    return {
        "version": v,
        "course": course,
        "other": other,
        "po": po,
        "co": co,
        "unit": unit,
        "content": content,
        "indicator": indicator,
        "scale": scale,
        "levels": levels,
        "instrument": instrument,
        "criterion": criterion,
    }


@pytest.mark.django_db
class TestStructure:
    def test_associations_stay_within_one_course(
        self, admin: User, design: dict[str, Any], client_for: Callable[..., Any]
    ) -> None:
        c = client_for(admin)
        foreign = LearningContent.objects.create(course=design["other"], title="Bucles")
        r = c.patch(
            f"{API}/performance-indicators/{design['indicator'].pk}/",
            {"contents": [foreign.pk]},
            format="json",
        )
        assert r.status_code == 400 and "contents" in r.json()
        r = c.patch(
            f"{API}/units/{design['unit'].pk}/", {"outcomes": [design["po"].pk]}, format="json"
        )
        assert r.status_code == 400 and "outcomes" in r.json()
        r = c.post(
            f"{API}/criteria/",
            {
                "instrument": design["instrument"].pk,
                "statement": "Claridad",
                "indicators": [design["indicator"].pk],
            },
            format="json",
        )
        assert r.status_code == 201, r.json()

    def test_descriptor_level_must_belong_to_the_instruments_scale(
        self, design: dict[str, Any]
    ) -> None:
        other = MasteryScale.objects.create(code="dos", name="Dos niveles")
        foreign = MasteryLevel.objects.create(scale=other, name="Logrado", order=1)
        with pytest.raises(ValidationError):
            CriterionDescriptor.objects.create(
                criterion=design["criterion"], level=foreign, description="x"
            )
        instrument = design["instrument"]
        instrument.scale = other
        with pytest.raises(ValidationError):  # descriptors exist for the current scale
            instrument.save()

    def test_design_is_locked_once_the_version_is_published(
        self, admin: User, design: dict[str, Any], client_for: Callable[..., Any]
    ) -> None:
        curriculum.publish_version(version_id=design["version"].pk, actor=admin)
        unit = LearningUnit.objects.get(pk=design["unit"].pk)
        unit.name = "Otro"
        with pytest.raises(LockedRecordError):
            unit.save()
        with pytest.raises(LockedRecordError):
            design["indicator"].delete()
        with pytest.raises(LockedRecordError):
            LearningContent.objects.create(course=design["course"], title="Nuevo")
        r = client_for(admin).delete(f"{API}/units/{design['unit'].pk}/")
        assert r.status_code == 400
        assert LearningUnit.objects.filter(pk=design["unit"].pk).exists()

    def test_draft_records_can_be_removed_with_change_permission(
        self,
        design: dict[str, Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        faculty: OrganizationalUnit,
        client_for: Callable[..., Any],
    ) -> None:
        editor = make_user("editor")
        grant(editor, ["learning_outcomes.change_learningcontent"], faculty)
        reader = make_user("reader")
        grant(reader, ["learning_outcomes.view_learningcontent"], faculty)
        url = f"{API}/content/{design['content'].pk}/"
        assert client_for(reader).delete(url).status_code == 403
        assert client_for(editor).delete(url).status_code == 204
        assert not design["indicator"].contents.exists()

    def test_a_record_others_depend_on_is_not_deleted(
        self, admin: User, design: dict[str, Any], client_for: Callable[..., Any]
    ) -> None:
        r = client_for(admin).delete(f"{API}/units/{design['unit'].pk}/")
        assert r.status_code == 400
        assert PerformanceIndicator.objects.filter(pk=design["indicator"].pk).exists()

    def test_lists_are_scoped_to_the_users_units(
        self,
        design: dict[str, Any],
        make_user: Callable[..., User],
        grant: Callable[..., Any],
        other_faculty: OrganizationalUnit,
        client_for: Callable[..., Any],
    ) -> None:
        outsider = make_user("outsider")
        grant(outsider, ["learning_outcomes.view_learningunit"], other_faculty)
        assert client_for(outsider).get(f"{API}/units/").json()["count"] == 0


@pytest.mark.django_db
class TestReportsAndCopy:
    def test_coverage_lists_design_gaps(self, design: dict[str, Any]) -> None:
        empty = LearningUnit.objects.create(course=design["course"], code="U2", name="Derivadas")
        PerformanceIndicator.objects.create(unit=empty, code="2.1", statement="Deriva")
        report = selectors.coverage(design["version"].pk)
        assert report["units_without_indicators"] == []
        assert report["indicators_without_content"] == ["MAT1 · 2.1"]
        assert report["indicators_without_criteria"] == ["MAT1 · 2.1"]
        assert report["course_outcomes_without_units"] == []
        assert report["totals"]["units"] == 2 and report["totals"]["indicators"] == 2

    def test_traceability_reaches_indicators_and_content(self, design: dict[str, Any]) -> None:
        chain = selectors.traceability(design["version"].pk)
        unit = chain[0]["supporting"][0]["units"][0]
        assert unit["code"] == "U1"
        assert unit["indicators"] == [
            {"code": "1.1", "statement": "Calcula", "contents": ["Definición de límite"]}
        ]

    def test_copy_into_a_new_draft_keeps_the_design(
        self, admin: User, design: dict[str, Any]
    ) -> None:
        v = design["version"]
        curriculum.publish_version(version_id=v.pk, actor=admin)
        draft = curriculum.new_draft_from(version_id=v.pk, label="2027", actor=admin)
        summary = services.copy_outcomes(source_id=v.pk, target_id=draft.pk, actor=admin)
        assert (summary["units"], summary["indicators"], summary["contents"]) == (1, 1, 1)
        assert summary["instruments"] == 1
        unit = LearningUnit.objects.get(course__version=draft)
        assert [o.code for o in unit.outcomes.all()] == ["CO1"]
        assert unit.outcomes.get().curriculum_version == draft
        indicator = unit.indicators.get()
        assert indicator.contents.get().course.version == draft
        criterion = AssessmentCriterion.objects.get(instrument__course__version=draft)
        assert criterion.indicators.get() == indicator
        assert criterion.descriptors.get().level == design["levels"][2]

    def test_new_draft_copies_corequisites(self, admin: User, design: dict[str, Any]) -> None:
        design["course"].corequisites.add(design["other"])
        v = design["version"]
        curriculum.publish_version(version_id=v.pk, actor=admin)
        draft = curriculum.new_draft_from(version_id=v.pk, label="2027", actor=admin)
        co = Course.objects.get(version=draft, code="MAT1").corequisites.get()
        assert (co.code, co.version) == ("PRG1", draft)


@pytest.mark.django_db(transaction=True)
def test_migration_turns_kinds_into_scopes_keeping_ids(faculty: OrganizationalUnit) -> None:
    executor = MigrationExecutor(connection)
    before = [("learning_outcomes", "0002_targets_assessment_counts_alignments")]
    after = [("learning_outcomes", "0004_course_design")]
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    Program = old.get_model("curriculum", "AcademicProgram")
    Version = old.get_model("curriculum", "CurriculumVersion")
    OldCourse = old.get_model("curriculum", "Course")
    Outcome = old.get_model("learning_outcomes", "LearningOutcome")
    Mapping = old.get_model("learning_outcomes", "OutcomeMapping")
    Level = old.get_model("learning_outcomes", "ContributionLevel")
    program = Program.objects.create(
        code="ING", name="Ing", level="undergraduate", modality="on_site", unit_id=faculty.pk
    )
    version = Version.objects.create(program=program, label="2026")
    course = OldCourse.objects.create(version=version, code="MAT1", name="Cálculo")
    rap = Outcome.objects.create(
        curriculum_version=version, kind="rap", code="RAP1", description="a"
    )
    raa = Outcome.objects.create(
        curriculum_version=version, kind="raa", code="RAA1", description="b", course=course
    )
    level = Level.objects.create(code="alto", name="Alto", value=3)
    mapping = Mapping.objects.create(raa=raa, rap=rap, level=level)

    executor = MigrationExecutor(connection)
    executor.migrate(after)
    new = executor.loader.project_state(after).apps
    Outcome = new.get_model("learning_outcomes", "LearningOutcome")
    Mapping = new.get_model("learning_outcomes", "OutcomeMapping")
    assert Outcome.objects.get(pk=rap.pk).scope == "program"
    assert Outcome.objects.get(pk=raa.pk).scope == "course"
    moved = Mapping.objects.get(pk=mapping.pk)
    assert (moved.course_outcome_id, moved.program_outcome_id, moved.level_id) == (
        raa.pk,
        rap.pk,
        level.pk,
    )
