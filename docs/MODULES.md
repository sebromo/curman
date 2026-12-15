# Modules

## Implemented

Declared in `backend/apps/module_registry/definitions.py` (single source of truth for codes,
dependencies and the foundational flag). "Foundational" modules cannot be disabled.

| Module | Kind | Contents | Depends on |
| --- | --- | --- | --- |
| `identity` | foundational | Custom `User` (+ `preferred_language`, `account_status`: pending/active/suspended/deactivated, `is_active` derived), `ExternalIdentity` keyed by `(issuer, subject)`, session/logout/language API, database cache table (throttling, lockout) | — |
| `audit` | foundational | Append-only `AuditRecord` (ORM guards + PostgreSQL trigger), read API, request correlation id | identity |
| `module_registry` | foundational | `ModuleState`, enable/disable services with dependency checks, API | audit |
| `organization` | foundational | Configurable unit types and hierarchy (materialized path), reorganization history, people, appointments, committees, memberships, the person's account (`Person.user`, one-to-one; former `UserPersonLink` kept read-only as history), institution profile and branding (single row, public read, PNG/JPEG logo checked by content), academic periods (at most one current), institutional setup status (`/setup-status/`, per section, scoped to the user). Its screens form the **Institution** area (`/institution`) | audit |
| `access_control` | foundational | Roles (sets of permissions), role assignments scoped to institution or an org subtree with escalation guards, `RoleBackend`, DRF base viewsets, `/context/` endpoint, `seed_roles`; account workflows (`AccountBackend`, login with lockout, password change/reset, hashed single-use activation and e-mail verification links, account lifecycle and identity administration `/users/`), institutional sign-in with OpenID Connect (ADR 0003) with providers managed by superusers in Administration > Authentication and encrypted client secrets (ADR 0005, `/auth-config/`), people managed together with their accounts (`/people/`, through `organization`'s public services and selectors), commands `reconcile_identities`, `issue_activation_link`, `check_oidc_providers`, `rotate_secrets_key` — here rather than in `identity` because they need authorization and audit | organization, audit, module_registry |
| `regulatory_framework` | foundational | Instruments with provenance (sources consulted, stored copies of their text with SHA-256 and a separate verification, required for publication), frameworks, versions, node types/nodes, process types, applicability rules and engine, dataset importer (`load_regulatory_dataset`), validation history, review/publication services, read API and screens. A **baseline dataset pending validation** is bundled but never loaded automatically | identity, audit, access_control |
| `evidence` | functional | Items with configurable categories and validity dates, immutable file versions (hash, private storage, structural content inspection), confidentiality, reasoned verification with append-only review history and optional separation of duties, usage (reuse) listing, generic links pinning a version to any record, authorized downloads; evidence requests (request → respond → accept/request correction/reject, cancel) with an append-only event log; addressee and requester are notified of each step | organization, notifications |
| `evaluation_engine` | functional | Versioned evaluation models and weighted criteria, optional discrete scale levels and qualitative result bands, evaluations, evaluator assignments restricting who scores, progress, immutable calculation snapshots, controlled recalculation. See [EVALUATION-METHODOLOGY.md](EVALUATION-METHODOLOGY.md) | organization, regulatory_framework |
| `curriculum` | functional | Programs, curriculum versions (immutable once published), courses with prerequisites and corequisites, version comparison, curricular reviews | organization |
| `learning_outcomes` | functional | Framework-neutral learning outcomes per curriculum version (program and course scopes; no institutional acronyms), configurable contribution levels, course-to-program contributions, regulatory alignments, recorded assessments. Course design: learning units containing performance indicators, learning content classified by an optional dimension (knowledge, skills, attitudes, responsibility, autonomy), associations course outcome ↔ unit, indicator ↔ content and criterion ↔ indicator (same course only), assessment instruments with criteria and rubric descriptors per mastery level, and institution-wide catalogs of assessment methods and mastery scales. Design records follow the curriculum version's lock (draft only) and are copied with outcomes into a new draft. Coverage/gap, achievement and traceability reports down to indicators and content | curriculum, regulatory_framework, evidence |
| `improvement_plans` | functional | Plans, actions, progress history, verification (needs linked evidence), deliverable acceptance, measurable objectives with baseline/target, follow-up measurements, approved effectiveness evaluations (evaluator cannot approve their own); three independent follow-up dimensions (verified execution, accepted deliverables, evaluated effectiveness) exposed through `effectiveness.dimensions_for`; public `create_plan`/`add_action` services | organization, evidence, indicators |
| `quality_processes` | functional | Self-evaluation, CNA accreditation and MEN qualified-registration processes: lifecycle with guarded transitions and history, framework-version pin with recorded applicability answer, requirements mapped from the pinned version (evidence attached per requirement), participants, findings, readiness, submission dossier, external decision and recommendations, improvement plans from findings; framework snapshot at activation; assessor assignments and individual assessments; deliberations with recorded consensus and dissent; formal judgments (versioned, approved judgments immutable and corrected by a reasoned new version) required before review; process activities; reports (PDF/XLSX/CSV) and historical comparison between processes with comparability warnings; archived processes read-only, retention periods per kind of process (no deletion) and an archive package (ZIP with manifest). See [QUALITY-PROCESSES.md](QUALITY-PROCESSES.md) | organization, regulatory_framework, curriculum, evidence, evaluation_engine, improvement_plans |
| `indicators` | functional | Versioned indicator definitions (purpose, direction, baseline, thresholds, framework-node links, responsible person), scoped publication and retirement, numeric and qualitative periodic values with append-only revisions, numerator/denominator validation, data validation by a second person, threshold alerts on validated values (notifications), trends across definition versions with comparability flags, all-or-nothing CSV import with preview. See [QUALITY-INDICATORS.md](QUALITY-INDICATORS.md) | organization, evidence, notifications |
| `notifications` | foundational | In-app notifications, per-user preferences per notification type, optional e-mail delivery by the `send_notification_emails` command | identity |
| `governance` | functional | Meetings of committees: agenda, attendance, quorum, minutes (approved minutes immutable), decisions, commitments with follow-up | organization, quality_processes, notifications |
| `workspace` | functional | Personal "my work" dashboard aggregating assignments, reviews, overdue items and notifications from other modules' selectors; `send_reminders` command | quality_processes, evidence, governance, improvement_plans, notifications |
| `master_tables` | functional | Configurable, versioned tabular formats (columns frozen once published), per-period/unit tables with validation, completeness, submit/approve workflow (submitter cannot approve; optional per format), XLSX/CSV export, file import (CSV, TXT, JSON, XLSX). Saved views process rows in PostgreSQL and feed Carbon Charts, indicators (each push records observations or revisions through the indicators module) and reports or dashboards (ordered text, view tables and charts, run for the reader; printed to PDF from the browser, XLSX export; issued as frozen read-only copies). Views can be copied to a new format version with their charts and feeds. No official formats are bundled. See [adr/0002-master-tables.md](adr/0002-master-tables.md) and [adr/0004-dataset-views.md](adr/0004-dataset-views.md) | organization, quality_processes, indicators |
| `common` (not a module) | support | Liveness/readiness endpoints, request-id middleware, exception handler, immutability helper, CSV/XLSX/PDF export helpers with spreadsheet-formula neutralisation | — |

`identity` deliberately has no institutional-person model: the person (`organization.Person`)
is the authoritative record and owns the link to its account (`Person.user`); every account
except a superuser's belongs to exactly one person (ADR 0003).

## Planned (not implemented)

Validated regulatory content (the bundled baseline is pending validation;
no MEN applicability rules, no aspects or weights of the CNA models); direct links from
quality-process requirements to indicator observations; institution-wide report templates
beyond the per-process reports. See "Known limitations" in `docs/ARCHITECTURE.md`.

The data pipeline is the product's core and is being built in this order (architecture review of
2026-12-14). Implemented: file import into master tables (CSV, TXT, JSON, XLSX); dataset views
(filter, group, aggregate, derived columns, run in PostgreSQL); Carbon Charts on views; indicators
fed by views (the indicator CSV import stays as a second path); reports and dashboards built from
views.

## Out of scope (by design)

Integrations with SIS, LMS, survey platforms or any other institutional system. People bring that
data in through the UI (file import or manual entry). See `AGENTS.md`.

A survey engine (designing, sending and collecting questionnaires). The `surveys` module was
removed on 2026-12-14; its migration `module_registry.0002_remove_surveys_module` drops its tables.
Survey results will be entered in the module their subject belongs to (research, alumni...).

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
