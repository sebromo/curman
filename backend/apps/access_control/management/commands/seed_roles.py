from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from apps.access_control.models import Role
from apps.access_control.serializers import APP_LABELS

ALL = "view add change delete"
# Never granted through a prefix or "*": they must be named explicitly (privacy, legal weight).
SENSITIVE = {"view_identified_responses"}
# code: (Spanish name, English name, {app: actions} or "*" for all apps, extra codename prefixes)
ROLES: dict[str, tuple[str, str, dict[str, str]]] = {
    "institutional_admin": (
        "Administrador institucional",
        "Institutional administrator",
        dict.fromkeys(APP_LABELS, "*"),
    ),
    "quality_coordinator": (
        "Coordinación de calidad",
        "Quality-management coordinator",
        {
            "evidence": "*",
            "evaluation_engine": "*",
            "improvement_plans": "*",
            "quality_processes": "*",
            "indicators": "*",
            "governance": "*",
            "master_tables": "*",
            "surveys": "view add change delete publish export",
            "curriculum": "view add change",
            "learning_outcomes": "view add change",
            "organization": "view",
            "regulatory_framework": "view",
            "audit": "view",
        },
    ),
    "regulatory_steward": (
        "Gestión normativa",
        "Regulatory steward",
        {
            # Official verification (verify_officially) is deliberately left out: confirming legal
            # authenticity is a separate responsibility, granted explicitly.
            "regulatory_framework": "view add change delete validate publish import",
            "organization": "view",
            "audit": "view",
        },
    ),
    "program_director": (
        "Dirección de programa",
        "Program director",
        {
            "evidence": "view add change",
            "improvement_plans": "view add change",
            "quality_processes": "view add change transition",
            "indicators": "view add change",
            "governance": "view add change",
            "master_tables": "view add change",
            "surveys": "view add change",
            "curriculum": "view add change",
            "learning_outcomes": "view add change",
            "organization": "view",
            "evaluation_engine": "view",
        },
    ),
    "evaluator": (
        "Evaluador",
        "Evaluator",
        {
            "evaluation_engine": "view change",
            "evidence": "view add",
            "organization": "view",
            "quality_processes": "view add_individualassessment change_individualassessment "
            "add_deliberationentry",
        },
    ),
    "committee_member": (
        "Miembro de comité",
        "Committee member",
        {
            "quality_processes": "view add_individualassessment change_individualassessment "
            "add_deliberationentry",
            "governance": "view",
            "evidence": "view",
            "organization": "view",
            "evaluation_engine": "view",
        },
    ),
    "evidence_contributor": (
        "Aportante de evidencias",
        "Evidence contributor",
        {
            "evidence": "view add change_evidenceitem",
            "quality_processes": "view_qualityprocess view_requirement",
            "organization": "view",
        },
    ),
    "reviewer": (
        "Revisor de solo lectura",
        "Read-only reviewer",
        dict.fromkeys(APP_LABELS, "view"),
    ),
}


class Command(BaseCommand):
    help = "Creates or refreshes the default system roles (idempotent)."

    @transaction.atomic
    def handle(self, *args: object, **options: object) -> None:
        for code, (name, name_en, grants) in ROLES.items():
            role, _created = Role.objects.update_or_create(
                code=code, defaults={"name": name, "name_en": name_en, "is_system": True}
            )
            perms: list[Permission] = []
            for app, actions in grants.items():
                qs = Permission.objects.filter(content_type__app_label=app)
                if actions != "*":
                    # A bare action ("view") covers every model of the app; a full codename
                    # ("add_individualassessment") covers exactly that permission.
                    tokens = actions.split()
                    prefixes = [t for t in tokens if "_" not in t]
                    exact = [t for t in tokens if "_" in t]
                    pattern = r"^(" + "|".join(prefixes) + ")_" if prefixes else r"^$"
                    qs = qs.filter(
                        (Q(codename__regex=pattern) & ~Q(codename__in=SENSITIVE))
                        | Q(codename__in=exact)
                    )
                else:
                    qs = qs.exclude(codename__in=SENSITIVE)
                perms += list(qs)
            role.permissions.set(perms)
            self.stdout.write(f"{code}: {len(perms)} permissions")
