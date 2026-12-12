# Modules

## Implemented

Declared in `backend/apps/module_registry/definitions.py` (single source of truth for codes,
dependencies and the foundational flag). "Foundational" modules cannot be disabled.

| Module | Kind | Contents | Depends on |
| --- | --- | --- | --- |
| `identity` | foundational | Custom `User` (+ `preferred_language`), session/logout/language API, database cache table (throttling, lockout) | — |
| `audit` | foundational | Append-only `AuditRecord` (ORM guards + PostgreSQL trigger), read API, request correlation id | identity |
| `module_registry` | foundational | `ModuleState`, enable/disable services with dependency checks, API | audit |
| `organization` | foundational | Configurable unit types and hierarchy (materialized path), reorganization history, people, appointments, committees, memberships, explicit user↔person links, institution profile and branding (single row, public read, PNG/JPEG logo checked by content), academic periods (at most one current) | audit |
| `access_control` | foundational | Roles (sets of permissions), role assignments scoped to institution or an org subtree with escalation guards, `RoleBackend`, DRF base viewsets, `/context/` endpoint, `seed_roles`; account workflows (login with lockout, password change/reset, user administration `/users/`) — here rather than in `identity` because they need authorization and audit | organization, audit, module_registry |
| `regulatory_framework` | foundational | Instruments with provenance (sources consulted), frameworks, versions, node types/nodes, process types, applicability rules and engine, dataset importer (`load_regulatory_dataset`), validation history, review/publication services, read API and screens. A **baseline dataset pending validation** is bundled but never loaded automatically | identity, audit, access_control |
| `evidence` | functional | Items with configurable categories and validity dates, immutable file versions (hash, private storage, structural content inspection), confidentiality, reasoned verification with append-only review history and optional separation of duties, usage (reuse) listing, generic links pinning a version to any record, authorized downloads | organization |
| `evaluation_engine` | functional | Versioned evaluation models and weighted criteria, optional discrete scale levels and qualitative result bands, evaluations, evaluator assignments restricting who scores, progress, immutable calculation snapshots, controlled recalculation. See [EVALUATION-METHODOLOGY.md](EVALUATION-METHODOLOGY.md) | organization, regulatory_framework |
| `curriculum` | functional | Programs, curriculum versions (immutable once published), courses/prerequisites, version comparison, curricular reviews | organization |
| `learning_outcomes` | functional | RAP/RAA, configurable contribution levels, mappings, assessments, coverage/gap report | curriculum |
| `improvement_plans` | functional | Plans, actions, progress history, verification (needs linked evidence), overdue/summary selectors; public `create_plan`/`add_action` services | organization, evidence |
| `quality_processes` | functional | Self-evaluation, CNA accreditation and MEN qualified-registration processes: lifecycle with guarded transitions and history, framework-version pin with recorded applicability answer, requirements mapped from the pinned version (evidence attached per requirement), participants, findings, readiness, submission dossier, external decision and recommendations, improvement plans from findings. See [QUALITY-PROCESSES.md](QUALITY-PROCESSES.md) | organization, regulatory_framework, curriculum, evidence, evaluation_engine, improvement_plans |
| `indicators` | functional | Versioned indicator definitions, scoped publication and retirement, periodic values with append-only revisions, numerator/denominator validation and audit history. See [QUALITY-INDICATORS.md](QUALITY-INDICATORS.md) | organization, evidence |
| `common` (not a module) | support | Liveness/readiness endpoints, request-id middleware, exception handler, immutability helper | — |

`identity` deliberately has no institutional-person model: accounts and people are separate
concepts linked only through `organization.UserPersonLink`.

## Planned (not implemented)

Surveys and reporting/exports, SIS/LMS integrations, notifications, and validated regulatory
content (the bundled baseline is pending validation; no MEN applicability rules, no aspects or
weights of the CNA models). Indicator trends, CSV imports, and direct links from quality-process
requirements to indicator observations remain planned. See "Known limitations" in
`docs/ARCHITECTURE.md`.

## Rules for adding a module

1. Create `backend/apps/<module>/` with models, `services.py`, `selectors.py`, serializers,
   views, `urls.py`, tests. Register in `INSTALLED_APPS` and `config/urls.py`.
2. Create `frontend/src/features/<module>/` and `src/locales/{es,en}/<module>.json`; register the
   namespace in `shared/i18n/index.ts` and lazy-load its routes.
3. Declare its dependencies here. No circular dependencies; other modules call its services and
   selectors only.
4. Keep foreign keys `PROTECT`; add constraints; write migrations; add authorization tests.
5. Update this document in the same change.

Add the module's `ModuleDefinition` in `module_registry/definitions.py` (tests validate the graph:
no cycles, no unknown dependencies, foundational modules never depend on functional ones). Every
API viewset sets `module_code`; a disabled module returns 403 for all of its endpoints while its
data stays in the database.
