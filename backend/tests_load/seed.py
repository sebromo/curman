"""Synthetic data volume for load tests. Run only through scripts/load-stack.sh.

The settings module (config.settings.load) refuses any database whose name does not end in
``_load``. ``--scale`` multiplies the per-faculty volume. At scale 1 the data is roughly that of
a mid-sized institution in its first years of use:

* 10 faculties with 4 programs each; about 90 accounts with system roles;
* a framework version with 12 factors and 60 characteristics;
* 120 quality processes (3 per program) with 72 requirements each (8 640);
* 3 600 evidence items with one version each, linked to half of the requirements;
* 2 400 process activities;
* 30 published indicators with 960 results (8 periods), each revised and validated;
* 50 notifications per account and 50 000 audit records.

The numbers are a starting point: the institution should set them from its own size before
treating a result as representative (docs/PRODUCTION-READINESS.md, gate G).
"""

from __future__ import annotations

import argparse
import datetime
import os
import random
import time
from decimal import Decimal

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.load")
django.setup()

from django.contrib.contenttypes.models import ContentType  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import transaction  # noqa: E402
from django.utils import timezone  # noqa: E402

from apps.access_control.models import Role, RoleAssignment, ScopeType  # noqa: E402
from apps.audit.models import AuditRecord  # noqa: E402
from apps.evidence.models import EvidenceItem, EvidenceLink, EvidenceVersion  # noqa: E402
from apps.identity.models import User  # noqa: E402
from apps.indicators import services as indicators  # noqa: E402
from apps.indicators.models import (  # noqa: E402
    IndicatorObservation,
    IndicatorObservationRevision,
    ObservationValidation,
)
from apps.notifications.models import Notification  # noqa: E402
from apps.organization.models import OrganizationalUnit, Person, UnitType  # noqa: E402
from apps.quality_processes.models import (  # noqa: E402
    ProcessActivity,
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

PASSWORD = os.environ.get("LOAD_PASSWORD", "Load-only-password-1")
STATUSES = [ProcessStatus.EVIDENCE_COLLECTION, ProcessStatus.EVALUATION, ProcessStatus.CLOSED]
PERIODS = [f"{year}-{half}" for year in (2023, 2024, 2025, 2026) for half in (1, 2)]


def account(username: str, *, superuser: bool = False) -> User:
    user = User.objects.create_user(
        username,
        password=PASSWORD,
        first_name=username,
        last_name="Carga",
        email=f"{username}@load.invalid",
        is_superuser=superuser,
        is_staff=superuser,
    )
    if not superuser:
        Person.objects.create(
            person_type="teacher",
            first_name=username,
            last_name="Carga",
            email=f"{username}@load.invalid",
            user=user,
        )
    return user


def assign(user: User, role: str, unit: OrganizationalUnit | None) -> None:
    RoleAssignment.objects.create(
        user=user,
        role=Role.objects.get(code=role),
        scope_type=ScopeType.UNIT if unit else ScopeType.INSTITUTION,
        scope_unit=unit,
    )


def framework(admin: User) -> list[FrameworkNode]:
    fw = RegulatoryFramework.objects.create(code="carga", domain="other", name="Modelo (carga)")
    factor = FrameworkNodeType.objects.create(framework=fw, code="factor", name="Factor", level=0)
    char = FrameworkNodeType.objects.create(
        framework=fw, code="caracteristica", name="Característica", level=1
    )
    version = FrameworkVersion.objects.create(
        framework=fw,
        label="2026",
        effective_from=datetime.date(2026, 1, 1),
        verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
    )
    nodes: list[FrameworkNode] = []
    position = 0
    for f in range(1, 13):
        position += 1
        parent = FrameworkNode.objects.create(
            version=version, node_type=factor, code=f"F{f}", name=f"Factor {f}", position=position
        )
        nodes.append(parent)
        for c in range(1, 6):
            position += 1
            nodes.append(
                FrameworkNode.objects.create(
                    version=version,
                    node_type=char,
                    parent=parent,
                    code=f"F{f}.C{c}",
                    name=f"Característica {f}.{c}",
                    position=position,
                )
            )
    FrameworkVersion.objects.filter(pk=version.pk).update(
        status=VersionStatus.PUBLISHED, published_at=timezone.now(), published_by=admin
    )
    return nodes


@transaction.atomic
def seed(scale: int) -> dict[str, int]:
    rng = random.Random(20261214)  # noqa: S311 (synthetic data, not security)
    call_command("seed_roles", verbosity=0)
    admin = account("load-admin", superuser=True)
    assign(account("load-quality"), "quality_coordinator", None)
    faculty_type = UnitType.objects.create(code="faculty", name="Facultad", name_en="Faculty")
    program_type = UnitType.objects.create(code="program", name="Programa", name_en="Program")
    nodes = framework(admin)
    requirement_ct = ContentType.objects.get_for_model(Requirement)

    for f in range(10 * scale):
        faculty = OrganizationalUnit.objects.create(
            code=f"FAC{f:02d}", name=f"Facultad {f}", type=faculty_type
        )
        coordinator = account(f"load-coord-{f}")
        assign(coordinator, "quality_coordinator", faculty)
        people = [coordinator]
        for i in range(5):
            contributor = account(f"load-contrib-{f}-{i}")
            assign(contributor, "evidence_contributor", faculty)
            people.append(contributor)
        for i in range(3):
            evaluator = account(f"load-eval-{f}-{i}")
            assign(evaluator, "evaluator", faculty)
            people.append(evaluator)
        persons = [p.person for p in people]

        programs = [
            OrganizationalUnit.objects.create(
                code=f"P{f:02d}{p}", name=f"Programa {f}.{p}", type=program_type, parent=faculty
            )
            for p in range(4)
        ]
        for unit in programs:
            for n, status in enumerate(STATUSES):
                process = QualityProcess.objects.create(
                    kind="self_evaluation",
                    subject_kind="institution",
                    responsible_unit=unit,
                    name=f"Autoevaluación {unit.code} {2024 + n}",
                    status=status,
                    judgment_depth=0,
                    created_by=coordinator,
                )
                requirements = Requirement.objects.bulk_create(
                    Requirement(
                        process=process,
                        framework_node=node,
                        code=node.code,
                        name=node.name,
                        depth=0 if node.parent_id is None else 1,
                        position=node.position,
                        status=rng.choice(["not_started", "in_progress", "ready"]),
                    )
                    for node in nodes
                )
                items = EvidenceItem.objects.bulk_create(
                    EvidenceItem(
                        name=f"Evidencia {process.pk}-{i}",
                        responsible_unit=unit,
                        created_by=rng.choice(people),
                        period=rng.choice(PERIODS),
                    )
                    for i in range(30)
                )
                versions = EvidenceVersion.objects.bulk_create(
                    EvidenceVersion(
                        item=item,
                        number=1,
                        storage_path=f"load/{item.pk}.pdf",
                        original_filename=f"{item.name}.pdf",
                        content_type="application/pdf",
                        size=1024,
                        sha256="0" * 64,
                        uploaded_by=item.created_by,
                    )
                    for item in items
                )
                EvidenceLink.objects.bulk_create(
                    EvidenceLink(
                        version=versions[i % len(versions)],
                        target_type=requirement_ct,
                        target_id=requirement.pk,
                        linked_by=coordinator,
                    )
                    for i, requirement in enumerate(requirements[::2])
                )
                ProcessActivity.objects.bulk_create(
                    ProcessActivity(
                        process=process,
                        title=f"Actividad {i}",
                        responsible=rng.choice(persons),
                        due_date=datetime.date(2026, 1, 1) + datetime.timedelta(days=i * 9),
                        status=rng.choice(["pending", "in_progress", "done"]),
                        created_by=coordinator,
                    )
                    for i in range(20)
                )

        for d in range(3):
            definition = indicators.create_definition(
                data={
                    "code": f"ind-{f}-{d}",
                    "name": f"Indicador {f}.{d}",
                    "definition": "Indicador sintético para pruebas de carga.",
                    "dimension": "Resultados",
                    "measurement_type": "percentage",
                    "unit": "%",
                    "frequency": "semester",
                    "source": "Carga",
                    "population": "Cohorte",
                    "numerator_definition": "N",
                    "denominator_definition": "D",
                    "target": Decimal("80"),
                    "threshold_warning": Decimal("70"),
                    "threshold_critical": Decimal("60"),
                    "responsible_unit": faculty,
                    "effective_from": datetime.date(2023, 1, 1),
                },
                actor=coordinator,
            )
            indicators.publish_definition(definition_id=definition.pk, actor=coordinator)
            for unit in programs:
                observations = IndicatorObservation.objects.bulk_create(
                    IndicatorObservation(
                        definition=definition,
                        period=period,
                        responsible_unit=unit,
                        created_by=coordinator,
                    )
                    for period in PERIODS
                )
                revisions = IndicatorObservationRevision.objects.bulk_create(
                    IndicatorObservationRevision(
                        observation=obs,
                        revision=1,
                        value=Decimal(rng.randint(50, 95)),
                        numerator=Decimal(rng.randint(50, 95)),
                        denominator=Decimal(100),
                        source="Carga",
                        created_by=coordinator,
                    )
                    for obs in observations
                )
                ObservationValidation.objects.bulk_create(
                    ObservationValidation(
                        revision=revision, decision="validated", actor=admin, alert_level="none"
                    )
                    for revision in revisions
                )

    users = list(User.objects.all())
    for user in users:
        Notification.objects.bulk_create(
            Notification(
                recipient=user,
                kind="assignment",
                title=f"Aviso {i}",
                link="/my-work",
                read_at=None if i % 5 == 0 else timezone.now(),
            )
            for i in range(50)
        )
    AuditRecord.objects.bulk_create(
        AuditRecord(
            actor=rng.choice(users),
            action="update",
            entity_type="quality_processes.requirement",
            entity_id=str(i),
        )
        for i in range(50_000 * scale)
    )
    return {
        "users": User.objects.count(),
        "processes": QualityProcess.objects.count(),
        "requirements": Requirement.objects.count(),
        "evidence items": EvidenceItem.objects.count(),
        "activities": ProcessActivity.objects.count(),
        "indicator results": IndicatorObservation.objects.count(),
        "notifications": Notification.objects.count(),
        "audit records": AuditRecord.objects.count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, default=1)
    args = parser.parse_args()
    started = time.monotonic()
    counts = seed(args.scale)
    for name, count in counts.items():
        print(f"{name:>18}: {count}")
    print(f"Seeded in {time.monotonic() - started:.0f} s.")


if __name__ == "__main__":
    main()
