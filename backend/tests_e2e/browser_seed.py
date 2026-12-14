"""Deterministic data for the browser end-to-end tests (frontend/e2e).

Run only through scripts/e2e-stack.sh, which recreates the disposable ``*_e2e`` database first.
The settings module (config.settings.e2e) refuses any other database.

Accounts use the system roles from ``seed_roles``, scoped as an institution would scope them, so
the browser tests exercise real authorization rather than one-off permission sets. Regulatory
content created here is fixture data for the tests, not a regulatory dataset.
"""

from __future__ import annotations

import datetime
import os
from decimal import Decimal

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.e2e")
django.setup()

from django.core.management import call_command  # noqa: E402
from django.db import transaction  # noqa: E402
from django.utils import timezone  # noqa: E402

from apps.access_control.models import Role, RoleAssignment, ScopeType  # noqa: E402
from apps.evaluation_engine.models import EvaluationModel, ScaleLevel  # noqa: E402
from apps.identity.models import User  # noqa: E402
from apps.indicators import services as indicators  # noqa: E402
from apps.organization.models import (  # noqa: E402
    AcademicPeriod,
    Committee,
    CommitteeMembership,
    OrganizationalUnit,
    Person,
    UnitType,
)
from apps.quality_processes.models import (  # noqa: E402
    Participant,
    ProcessStatus,
    QualityProcess,
    Requirement,
)
from apps.regulatory_framework.models import (  # noqa: E402
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    RegulatoryFramework,
    VerificationStatus,
    VersionStatus,
)

PASSWORD = os.environ.get("E2E_PASSWORD", "E2e-only-password-1")


def user(username: str, first: str, last: str, *, superuser: bool = False) -> User:
    account = User.objects.create_user(
        username,
        password=PASSWORD,
        first_name=first,
        last_name=last,
        email=f"{username}@example.org",
        is_superuser=superuser,
        is_staff=superuser,
    )
    if not superuser:
        # Every ordinary account belongs to a person (ADR 0003).
        Person.objects.create(
            person_type="teacher",
            first_name=first,
            last_name=last,
            email=f"{username}@example.org",
            user=account,
        )
    return account


def assign(account: User, role_code: str, unit: OrganizationalUnit | None) -> None:
    RoleAssignment.objects.create(
        user=account,
        role=Role.objects.get(code=role_code),
        scope_type=ScopeType.UNIT if unit else ScopeType.INSTITUTION,
        scope_unit=unit,
    )


def person_for(account: User, admin: User) -> Person:
    return Person.objects.get(user=account)


@transaction.atomic
def seed() -> None:
    call_command("seed_roles", verbosity=0)

    unit_type = UnitType.objects.create(code="faculty", name="Facultad", name_en="Faculty")
    faculty = OrganizationalUnit.objects.create(
        code="FING", name="Facultad de Ingeniería", type=unit_type
    )
    other = OrganizationalUnit.objects.create(
        code="FMED", name="Facultad de Medicina", type=unit_type
    )
    AcademicPeriod.objects.create(
        code="2026-1",
        name="2026 primer semestre",
        start_date=datetime.date(2026, 1, 15),
        end_date=datetime.date(2026, 6, 30),
        is_current=True,
    )

    admin = user("e2e-admin", "Ada", "Admin", superuser=True)
    coordinator = user("e2e-coord", "Carmen", "Coordinadora")
    assign(coordinator, "quality_coordinator", faculty)
    contributor = user("e2e-contrib", "Diego", "Aportante")
    assign(contributor, "evidence_contributor", faculty)
    outsider = user("e2e-outsider", "Olga", "Otra")
    assign(outsider, "quality_coordinator", other)
    user("e2e-lockout", "Luis", "Bloqueo")  # no roles; used only by the lockout spec

    committee = Committee.objects.create(
        name="Comité de autoevaluación", committee_type="self_evaluation", responsible_unit=faculty
    )
    assessors = []
    for username, first in (("e2e-ana", "Ana"), ("e2e-beto", "Beto")):
        account = user(username, first, "Evaluador")
        assign(account, "evaluator", faculty)
        assign(account, "committee_member", faculty)
        person = person_for(account, admin)
        CommitteeMembership.objects.create(
            committee=committee, person=person, start_date=datetime.date(2025, 1, 1)
        )
        assessors.append(person)

    # A published framework version and evaluation model (fixture data, see module docstring).
    framework = RegulatoryFramework.objects.create(
        code="e2e-autoevaluacion", domain="other", name="Modelo de autoevaluación (E2E)"
    )
    factor = FrameworkNodeType.objects.create(
        framework=framework, code="factor", name="Factor", level=0
    )
    version = FrameworkVersion.objects.create(
        framework=framework,
        label="2026",
        effective_from=datetime.date(2026, 1, 1),
        verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
    )
    nodes = [
        FrameworkNode.objects.create(
            version=version,
            node_type=factor,
            code=f"F{i}",
            name=name,
            position=i,
            verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
        )
        for i, name in ((1, "Proyecto educativo"), (2, "Profesores"))
    ]
    FrameworkVersion.objects.filter(pk=version.pk).update(
        status=VersionStatus.PUBLISHED, published_at=timezone.now(), published_by=admin
    )
    model = EvaluationModel.objects.create(code="e2e-escala", name="Escala institucional")
    for value, label in ((1, "Bajo"), (3, "Medio"), (5, "Alto")):
        ScaleLevel.objects.create(model=model, value=Decimal(value), label=label)
    EvaluationModel.objects.filter(pk=model.pk).update(status="published")

    process = QualityProcess.objects.create(
        kind="self_evaluation",
        subject_kind="institution",
        responsible_unit=faculty,
        name="Autoevaluación institucional E2E",
        evaluation_model_id=model.pk,
        framework_version=version,
        status=ProcessStatus.EVALUATION,
        judgment_depth=0,
        created_by=coordinator,
    )
    for node in nodes:
        Requirement.objects.create(
            process=process,
            framework_node=node,
            code=node.code,
            name=node.name,
            position=node.position,
        )
    for person in assessors:
        Participant.objects.create(process=process, person=person, role="evaluator")

    definition = indicators.create_definition(
        data={
            "code": "tasa-graduacion",
            "name": "Tasa de graduación",
            "definition": "Proporción de la cohorte que se gradúa en el tiempo previsto.",
            "dimension": "Resultados académicos",
            "measurement_type": "percentage",
            "unit": "%",
            "frequency": "annual",
            "source": "Sistema de información académica",
            "population": "Estudiantes de la cohorte",
            "numerator_definition": "Graduados en el tiempo previsto",
            "denominator_definition": "Estudiantes de la cohorte",
            "target": Decimal("70.0000"),
            # 2025 (74 %) lands between them: a warning when it is validated.
            "threshold_warning": Decimal("76.0000"),
            "threshold_critical": Decimal("72.0000"),
            "responsible_unit": faculty,
            "effective_from": datetime.date(2024, 1, 1),
        },
        actor=coordinator,
    )
    indicators.publish_definition(definition_id=definition.pk, actor=coordinator)


if __name__ == "__main__":
    seed()
    print("E2E data seeded.")
