# AGENTS.md — CurMan

Authoritative instructions for AI coding agents. `.github/copilot-instructions.md` and
`.github/instructions/` only point here or narrow it down; never let them contradict this file.
Documentation in `docs/` describes what is **implemented**; keep it honest when you change code.

## Purpose and scope

CurMan is an organization-agnostic academic quality-management platform. It can be configured for
different institutions; the bundled CNA/MEN baseline is reusable Colombian regulatory reference
data, not institution-specific configuration. Scope: regulatory framework management,
self-evaluation, high-quality accreditation, qualified registration (_registro calificado_),
curriculum and learning outcomes, evidence, improvement plans, indicators, a configurable scoring engine,
organization/personnel, and central identity/authorization/audit. It is one integrated product,
not independent apps sharing a login. `docs/MODULES.md` lists what exists today versus what is
planned. Never present planned capabilities as implemented.

**The core is the data pipeline.** Users define their own tables (datasets, today the
`master_tables` module), enter rows or import files (CSV, TXT, JSON, XLSX) through the UI, process
them with saved views (filter, group, aggregate, derived columns, run in PostgreSQL), and turn
views into charts, indicators and reports. New analytical features build on that one pipeline;
they never add another import path or another private store of numbers.

**No integrations.** CurMan never connects to SIS, LMS, survey platforms or other institutional
systems: no connectors, sync jobs, webhooks or API clients for them. People gather that data
themselves and bring it in through the UI as a file or by hand. Do not propose or build
integrations.

**No survey engine.** CurMan does not design, send or collect surveys; the former `surveys`
module was removed. People run surveys with any outside tool. Their results will be entered in
the module their subject belongs to (for example research or alumni), not in a survey module.

Archived plans in `docs/archive/` are history, not instructions.

Do not invent academic, legal or regulatory rules. When something is unknown, make it
configurable, record the assumption, and flag what needs institutional or legal validation.
This is a distinct product: do not merge it with, or modify, any other project in the workspace.

## Stack (fixed)

- Backend: Python 3.14, Django 6.1, Django REST Framework, drf-spectacular (OpenAPI), PostgreSQL 18.
- Frontend: React 19, TypeScript (strict), Vite, React Router, i18next, IBM Carbon
  (`@carbon/react`, `@carbon/icons-react`) as the only design system, Carbon Charts
  (`@carbon/charts-react`) as the only chart library, `openapi-fetch` over the generated types,
  TanStack Query (`@tanstack/react-query`, ADR 0006) as the only cache of server data.
- Keep the stack lean: prefer Django, DRF and Carbon built-ins over new packages. Do not add
  another UI kit, CSS framework, chart library (Recharts, ECharts, Chart.js), diagram editor
  (React Flow), second data-fetching cache (SWR) or dataframe library (pandas, polars) without
  an ADR that shows Carbon or the standard library cannot do the job.
- Deployment: Docker Compose with PostgreSQL, the Django app (gunicorn) and Nginx.
- Tooling: uv (`pyproject.toml` + `uv.lock`), ruff, mypy (django-stubs), pytest-django, ESLint,
  Prettier, Vitest + Testing Library.
- TypeScript stays on 6.0.x until `typescript-eslint` supports 7.

Do not add Redis, Celery, message brokers, Kubernetes, Elasticsearch, microservices, separate
databases per module, a second ORM or a second backend framework. Institutional single sign-on is
supported only as an OpenID Connect *client* (ADR 0003), with providers managed by superusers in
Administration > Authentication and client secrets encrypted with `CURMAN_SECRETS_KEY` (ADR 0005)
or set by environment variables; do not add an identity server, user federation or automatic
account provisioning.
Background work starts as Django management commands. Introduce more infrastructure only for a
measured, concrete requirement, and record it as an ADR.

## Architecture: modular monolith

One deployable backend, one PostgreSQL database, one frontend. Functional areas are Django apps
under `backend/apps/<module>/` and feature folders under `frontend/src/features/<module>/`.

- A module owns its models, business rules, services, selectors, serializers, views, permissions,
  URLs and tests. Other modules use its public service/selector functions, never its models'
  internals (no cross-module writes, no importing another module's serializers or views).
- Dependencies point from functional modules to foundational ones (identity, organization,
  access control, module registry, audit, regulatory framework, evidence). No circular
  dependencies. Declare every dependency in `docs/MODULES.md`.
- Essential workflows are explicit, transactional service calls. No Django signals, and no
  asynchronous messaging, for business-critical behavior.
- Keep `backend/common/` small and free of business logic.
- No generic repositories, no EAV for core academic/regulatory concepts, no plugin loaders, no
  microfrontends. Prefer ordinary Django over ceremony.

## Backend conventions

- Settings live in `backend/config/settings/` (`base`, `development`, `production`, `test`).
  Configuration comes from environment variables; the production module refuses to start with
  missing or insecure values. Never commit secrets; `.env` is ignored, `.env.example` is committed.
- Business rules live in models (invariants), `services.py` (write use cases, decorated with
  `transaction.atomic`, row-locking with `select_for_update` where races matter) and
  `selectors.py` (reads). Never only in serializers or views.
- API: `/api/v1/…`, DRF, JSON only, session authentication with CSRF. Server-side pagination and
  filtering for collections: set `search_fields` (DRF `SearchFilter`, made case- and
  accent-insensitive with PostgreSQL `unaccent`), `filter_fields` (exact
  match) and, only to narrow the default, `ordering_fields` (DRF `OrderingFilter`) on the
  scoped viewsets (`access_control/filters.py`); do not hand-build query-parameter parsing. Annotate views with `drf-spectacular` so the schema stays complete;
  after API changes run `scripts/generate-api-types.sh` and commit `openapi/schema.yaml` and
  `frontend/src/shared/api/schema.d.ts`.
- Do not expose stack traces, SQL or secrets. Use `gettext` for user-visible messages.
- Type-annotate code (mypy strict). Format and lint with ruff.

## Database and migrations

- PostgreSQL only (also for tests). Enforce integrity in the database: foreign keys,
  unique/check constraints, indexes. Use `on_delete=PROTECT`; never cascade-delete institutional
  history — deactivate or archive instead.
- Schema changes only through Django migrations; commit them. Do not edit applied migrations.
  Never alter data from startup scripts; use explicit management commands.
- The application role owns its database but is not a PostgreSQL superuser.

## Security and authorization

- Authentication identifies; authorization decides. Enforce permissions, module state,
  organizational scope, ownership and process state in the backend for every operation; hiding
  UI is not security. Test that unauthorized direct API calls fail.
- Do not infer identity or permissions from email equality or display names; use explicit
  relationships. Keep organizational affiliation, committee membership and platform authorization
  as separate concepts.
- Identity model (ADR 0003): `organization.Person` is the authoritative record of an individual;
  every non-superuser `identity.User` belongs to exactly one person (`Person.user`) and is
  created only through the person. External identities are keyed by `(issuer, subject)`, never
  by e-mail.
- No public administrator self-registration. The first administrator is created by the operator
  with `manage.py createsuperuser`.
- Validate uploads, store files privately, serve them only through authorized endpoints.
- Do not record passwords, tokens or unnecessary personal data in logs or audit records.

## Frontend conventions

- Feature-based structure: `app/` (routing, layout, providers), `shared/` (reusable pieces, API
  client, i18n), `features/<module>/`. Lazy-load feature routes.
- Strict TypeScript. No `any`, no unchecked assertions, no `@ts-ignore`. Use the generated API types.
- Call the API through the typed client (`api` and `unwrap` in `shared/api/typed.ts`,
  `openapi-fetch` over `schema.d.ts`), so paths, parameters and bodies are compiler-checked.
  `apiRequest` remains only for paths chosen at run time (the generic `ResourceList`, dynamic
  actions); move other calls to `api` when you touch them. Load data with `useQuery` and the
  shared `queryClient` (`shared/api/query.ts`) or `useApiData`, not hand-written effects. Detail actions that return a plain
  list set `pagination_class=None` so the schema matches the response.
- Use Carbon components for every control, table, tag and tile; do not add native `<button>`,
  `<input>`, `<select>`, `<textarea>` or `<table>` elements or new custom class aliases in SCSS.
  Convert older screens to Carbon when you next change them. See `docs/DESIGN-SYSTEM.md`.
- Charts use Carbon Charts only, lazy-loaded on the routes that need them.
- The backend owns business rules and authorization; the frontend presents them.
- Accessible, responsive UI; loading, empty and error states for every data view.

## Internationalization (mandatory)

- Spanish (`es`) is the default and primary language; English (`en`) is fully supported.
- No hardcoded user-facing text in React (ESLint enforces it). Use translation keys in
  `frontend/src/locales/{es,en}/<module>.json`, one namespace per module, registered in
  `shared/i18n/index.ts`. Add every key to both languages (a test enforces parity).
- Format dates, numbers, percentages and currency only through `shared/i18n/format.ts`.
- Backend strings use `gettext`; Spanish catalogs live in `backend/locale/es/`.
- Regulatory and official texts keep their original wording. Translations are explicit,
  non-authoritative `*_en` fields and never replace the original. See `docs/I18N.md`.

## Regulatory framework principles

- The CNA/MEN framework is dynamic and data-driven: requirements, factors, characteristics,
  weights and procedures are versioned data, never hardcoded in Python or React.
- A framework version is a verified, dated, immutable-once-published record with effective dates,
  sources, supersession and transitional provisions. Processes and evaluations keep the exact
  version, criteria and weights they used; new versions never rewrite history.
- Distinguish officially verified, institutionally validated and pending-validation content.
  AI-generated or unverified extractions are never official requirements.
- Ordinary regulatory updates must not need code changes. See `docs/REGULATORY-FRAMEWORK.md`.

## Testing and quality gates

Run `scripts/check.sh` before declaring work complete. It runs backend migrations check, ruff,
mypy, pytest (PostgreSQL), OpenAPI freshness, and frontend typecheck, ESLint, Prettier and
Vitest. Add tests with every feature: domain rules, constraints, services, API validation,
authorization and historical preservation. Never suppress tests or type errors to get green.

## Deployment

`compose.yaml` runs `db`, `migrate` (explicit one-shot), `app` and `web` (Nginx). Operators install
and update with `install.sh`, which builds on a temporary builder and leaves no build cache or
replaced images behind; keep it that way. Only `web` publishes a port; the database is on an internal network. Production requires HTTPS at the
proxy; plain HTTP is only for local trials (`CURMAN_ALLOW_INSECURE_HTTP=true`). See `docs/DEVELOPMENT.md`.

## Prohibited

Hardcoded regulatory content; secrets in Git; SQLite anywhere; cascade deletion of institutional
records; business logic in signals; authorization only in the frontend; claiming features that
are not implemented; unrequested infrastructure; editing files outside this project.
