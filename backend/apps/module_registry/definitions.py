"""Declarative module registry. Adding a module = adding a definition here (see docs/MODULES.md).

Definitions live in code (they describe what is deployed); only the enabled/disabled state of
functional modules is stored in the database.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleDefinition:
    code: str
    name: str
    name_en: str
    description: str
    requires: tuple[str, ...] = ()
    foundational: bool = False
    version: str = "0.1.0"
    view_permission: str = ""


DEFINITIONS: tuple[ModuleDefinition, ...] = (
    ModuleDefinition(
        "identity", "Identidad", "Identity", "Cuentas y autenticación", foundational=True
    ),
    ModuleDefinition(
        "organization",
        "Organización y personal",
        "Organization and personnel",
        "Estructura institucional, personas, comités",
        foundational=True,
        view_permission="organization.view_organizationalunit",
    ),
    ModuleDefinition(
        "access_control",
        "Control de acceso",
        "Access control",
        "Roles y permisos con alcance organizacional",
        foundational=True,
        view_permission="access_control.view_role",
    ),
    ModuleDefinition(
        "module_registry",
        "Registro de módulos",
        "Module registry",
        "Activación de módulos funcionales",
        foundational=True,
        view_permission="module_registry.view_modulestate",
    ),
    ModuleDefinition(
        "audit",
        "Auditoría",
        "Audit",
        "Trazabilidad de operaciones",
        foundational=True,
        view_permission="audit.view_auditrecord",
    ),
    ModuleDefinition(
        "notifications",
        "Notificaciones",
        "Notifications",
        "Avisos en la aplicación y por correo",
        requires=("identity",),
        foundational=True,
    ),
    ModuleDefinition(
        "regulatory_framework",
        "Marco regulatorio",
        "Regulatory framework",
        "Instrumentos y versiones del marco CNA/MEN",
        requires=("audit", "access_control"),
        foundational=True,
        view_permission="regulatory_framework.view_frameworkversion",
    ),
    ModuleDefinition(
        "evidence",
        "Evidencias",
        "Evidence",
        "Repositorio institucional de evidencias",
        requires=("organization", "notifications"),
        view_permission="evidence.view_evidenceitem",
    ),
    ModuleDefinition(
        "evaluation_engine",
        "Motor de evaluación",
        "Evaluation engine",
        "Modelos de evaluación y puntaje ponderado",
        requires=("organization", "regulatory_framework"),
        view_permission="evaluation_engine.view_evaluation",
    ),
    ModuleDefinition(
        "curriculum",
        "Currículo",
        "Curriculum",
        "Programas, planes de estudio y vigilancia curricular",
        requires=("organization",),
        view_permission="curriculum.view_academicprogram",
    ),
    ModuleDefinition(
        "learning_outcomes",
        "Resultados de aprendizaje",
        "Learning outcomes",
        "RAP/RAA, mapeo y cobertura",
        requires=("curriculum",),
        view_permission="learning_outcomes.view_learningoutcome",
    ),
    ModuleDefinition(
        "improvement_plans",
        "Planes de mejoramiento",
        "Improvement plans",
        "Planes, acciones y seguimiento",
        requires=("organization", "evidence", "indicators"),
        view_permission="improvement_plans.view_improvementplan",
    ),
    ModuleDefinition(
        "indicators",
        "Indicadores",
        "Indicators",
        "Definición, seguimiento y trazabilidad de indicadores institucionales",
        requires=("organization", "evidence"),
        view_permission="indicators.view_indicatordefinition",
    ),
    ModuleDefinition(
        "quality_processes",
        "Procesos de calidad",
        "Quality processes",
        "Autoevaluación, acreditación en alta calidad y registro calificado",
        requires=(
            "organization",
            "regulatory_framework",
            "curriculum",
            "evidence",
            "evaluation_engine",
            "improvement_plans",
        ),
        view_permission="quality_processes.view_qualityprocess",
    ),
    ModuleDefinition(
        "governance",
        "Comités y reuniones",
        "Committees and meetings",
        "Reuniones, actas, decisiones y compromisos",
        requires=("organization", "quality_processes", "notifications"),
        view_permission="governance.view_meeting",
    ),
    ModuleDefinition(
        "workspace",
        "Mi trabajo",
        "My work",
        "Tablero personal de pendientes y recordatorios",
        requires=(
            "quality_processes",
            "evidence",
            "governance",
            "improvement_plans",
            "notifications",
        ),
    ),
    ModuleDefinition(
        "surveys",
        "Encuestas",
        "Surveys",
        "Diseño, aplicación y análisis de encuestas",
        requires=("organization", "quality_processes", "indicators", "notifications"),
        view_permission="surveys.view_survey",
    ),
    ModuleDefinition(
        "master_tables",
        "Cuadros maestros",
        "Master tables",
        "Formatos configurables y versionados de información institucional por periodo",
        requires=("organization", "quality_processes"),
        view_permission="master_tables.view_mastertabledefinition",
    ),
)

BY_CODE = {d.code: d for d in DEFINITIONS}


def validate_definitions(definitions: tuple[ModuleDefinition, ...] = DEFINITIONS) -> None:
    """Raises ValueError for unknown dependencies, circular dependencies, or foundational modules
    that depend on functional ones."""
    by_code = {d.code: d for d in definitions}
    for d in definitions:
        for dep in d.requires:
            if dep not in by_code:
                raise ValueError(f"{d.code} requires unknown module {dep}")
            if d.foundational and not by_code[dep].foundational:
                raise ValueError(f"foundational {d.code} cannot depend on functional {dep}")

    visiting: set[str] = set()
    done: set[str] = set()

    def visit(code: str) -> None:
        if code in done:
            return
        if code in visiting:
            raise ValueError(f"circular module dependency at {code}")
        visiting.add(code)
        for dep in by_code[code].requires:
            visit(dep)
        visiting.discard(code)
        done.add(code)

    for d in definitions:
        visit(d.code)
