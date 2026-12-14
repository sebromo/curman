# Architecture

## Style

A **modular monolith**: one Django project, one PostgreSQL database, one React application, one
deployment. Functional areas are separate Django apps and frontend feature folders with explicit
dependencies. There are no microservices, queues or caches (an intentional decision; see AGENTS.md).

## Repository layout (implemented)

```
backend/
  config/          settings (base/development/production/test), urls, wsgi/asgi
  common/          health endpoints (liveness, readiness)
  apps/
    identity/ audit/ module_registry/ organization/ access_control/
    regulatory_framework/ evidence/ evaluation_engine/ curriculum/   (regulatory data in regulatory_framework/data/)
    learning_outcomes/ improvement_plans/ quality_processes/ indicators/   (see docs/MODULES.md)
  locale/es/       Spanish message catalog (.po committed, .mo built)
frontend/src/
  app/             routing, application shell (Carbon UI Shell), navigation, language switcher
  design-system/   CurMan Design System on IBM Carbon: theme, tokens, styles, shared UI components
  shared/          API client, generated API types, i18n and formatting, ResourceList
  features/        identity, home, organization, regulatory, evidence, evaluation-engine,
                   curriculum, learning-outcomes, quality, indicators, improvement-plans,
                   administration (module toggles, roles, audit)
  locales/{es,en}/ translation resources, one JSON file per module
docker/            Nginx config, PostgreSQL init script
openapi/schema.yaml   generated API contract
```

New modules follow the convention in [`MODULES.md`](MODULES.md); folders are not created until
they are implemented.

## Request flow

Browser → Nginx (static SPA; proxies `/api`, `/static`) → gunicorn/Django → PostgreSQL.
The SPA and API share one origin, so authentication is Django's **session cookie with CSRF
protection** (no JWT). The SPA reads the `csrftoken` cookie and sends `X-CSRFToken` on unsafe
requests; login itself is CSRF-protected.

## Backend conventions

- `ATOMIC_REQUESTS=True`: each API request is one transaction (health endpoints opt out).
- Writes are explicit service functions (`services.py`) that use `transaction.atomic` and
  `select_for_update`. Reads that grow complex go in `selectors.py`.
- Authorization: see the section below.
- Database integrity: unique/check constraints plus `PROTECT` foreign keys. Historical records are
  protected from modification at the model layer in addition to constraints.
- API contract: drf-spectacular produces `openapi/schema.yaml`; `openapi-typescript` generates
  `frontend/src/shared/api/schema.d.ts`. `scripts/check.sh` fails if the schema is stale.
  `/api/v1/schema/` is served to administrators only.

## Frontend conventions

Feature folders own screens and API calls; `shared/` has only reusable pieces. Routes are
lazy-loaded. All text comes from translation keys and all value formatting from
`shared/i18n/format.ts`. Strict TypeScript, ESLint with `i18next/no-literal-string`.
Screens are built from the CurMan Design System (IBM Carbon); see
[`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md).

## Deployment

`compose.yaml`: `db` (PostgreSQL 18, volume `db_data`), `migrate` (one-shot `manage.py migrate`,
run on every `up`), `app` (gunicorn, non-root, volume `private_files` for future evidence files)
and `web` (Nginx, the only published port). `db` is on an internal network with no host or
internet access. The PostgreSQL superuser password is used only by the database and one-shot
`db-init` service. The application connects as an unprivileged role that owns only its database;
the role and database are idempotently reconciled by `docker/postgres/ensure-app-role.sh`
without resetting persistent data.

Production settings validate configuration at startup (strong `DJANGO_SECRET_KEY`, explicit
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, database password) and enable secure
cookies, HSTS and HTTPS redirects unless `CURMAN_ALLOW_INSECURE_HTTP=true` (local trials only).
TLS is expected to terminate at an institutional reverse proxy in front of Nginx that sets
`X-Forwarded-Proto`.

## Core institutional data and functional modules

CurMan is organized around the institution's academic and administrative reality. **Core
institutional data** is the information every functional module builds on: the institution
profile, organizational unit types, organizational units and their hierarchy, academic periods,
people and their positions (appointments), and committees with their members. It is owned by the
foundational `organization` module, which cannot be disabled, so its availability never depends
on a functional module. Functional modules reference these records through foreign keys and read
them through the organization API or selectors; they never copy them or own their lifecycle.

| Concept | Owner | Notes |
| --- | --- | --- |
| Institution profile, unit types, units, periods, people, appointments, committees, memberships | `organization` (foundational) | Configured in the **Institution** area (`/institution`). |
| Academic programs | `curriculum` (functional) | A product decision keeps programs with the curriculum; quality processes therefore require the curriculum module. Moving programs to the core would also rename their audit entity type and permission identifiers. |
| Academic levels and modalities | Fixed choices on `AcademicProgram` | Not configurable catalogs; making them configurable needs an institutional/legal decision. |
| Evaluation models, indicator definitions, evidence categories, master-table formats, regulatory process types | Their functional module (or `regulatory_framework`) | Functional configuration, not core data. |

Four concepts are kept separate: a module being **enabled** (`module_registry`), a user being
**authorized** (roles with organizational scope), a section being **configured** (it has usable
records) and a record being **eligible** (active, published, in draft… as the workflow requires).
Disabling a functional module hides its screens and makes its API refuse every request while its
records stay in the database untouched; it never affects core institutional data or the
relationships other modules hold to it.

### Institutional setup

`GET /api/v1/organization/setup-status/` reports, for the signed-in user and in configuration
order, each foundational section: whether the platform needs it (`mandatory`), the sections its
forms need (`requires`: units need unit types, committees need units), its state (`complete`,
`missing`, `inactive_only` or `no_permission`), its record counts and whether the user may add
to it. Counts are limited to the user's organizational scope and omitted for sections the user
cannot view. The Institution area and the Home page use it; it never creates records.

### Dependencies between forms

A creation form can depend on other records in four ways, handled consistently by `ResourceList`
(see `docs/DESIGN-SYSTEM.md`):

- **Core institutional dependency** (a unit, a person, a committee): the related record can be
  created from the form itself, through the same API and fields as the Institution area, and comes
  back selected; the form keeps everything already typed.
- **Functional configuration or lifecycle dependency** (a published evaluation model, a draft
  curriculum version, regulatory process types): when nothing eligible exists the form is
  replaced by the prerequisites, saying whether records are missing, exist but are not eligible,
  are not visible to the user or belong to a disabled module, with a way to configure them when
  the user may.
- **Process-specific dependency** (an improvement action needs a plan): created in place when
  that is a simple record (a plan), otherwise listed as a prerequisite.
- **Optional relationship**: never blocks creation.

The backend remains the authority: every relationship, lifecycle and permission rule is
validated by serializers, services and database constraints whatever the interface.

## Authorization

`access_control.services.has_permission(user, "app.codename", unit=None)` is the single decision
point. Roles hold Django permissions; `RoleAssignment`s attach a role to a user for the whole
institution or for an organizational unit **and its descendants** (path-prefix match), with
validity dates. Views derive from `ScopedViewSet`/`ScopedReadOnlyViewSet`, which enforce, in order:
authentication, module enabled, role permission, object-level scope (404 for rows outside scope),
create-time scope on the target unit, and audit of create/update. Domain services re-check
permissions with `require()` so rules hold outside HTTP. `user.has_perm` also honors roles
(global check). Superusers pass every permission check but are still blocked by disabled modules.

Committees, memberships and appointments are organizational facts, **not** permissions.

## Historical preservation

Published regulatory versions, curriculum versions, evaluation models and their criteria/courses
are immutable (model-level guards that read the *stored* status, plus database constraints where
possible). Evaluation results are immutable snapshots including weights and scores; changing a
model later never alters them. Evidence versions are append-only and links pin an exact version.
Foreign keys are `PROTECT`; units, people and plans are deactivated, never deleted.

## Known limitations

- Deletion is not exposed by the API. Archived quality processes are read-only, and their retention
  periods are shown, never enforced by deletion: disposal belongs to the institution's
  records-management system, which receives the archive package. Other records (evidence items,
  meetings, datasets) have no retention periods of their own yet.
- Scope model has institution and organizational-unit scopes only (no committee/process scopes).
- Disabling a module does not yet check for "active processes"; it only blocks new operations and
  dependent modules. No export view for disabled modules.
- Audit trail is protected by ORM guards and a database trigger, not cryptographically; the
  database owner could drop the trigger. Only create/update and key service operations are audited.
- No structured JSON logging (logs carry the request id). There are no SIS/LMS integrations, by
  design: institutional data comes in through file import.
- Background work (reminders, notification e-mails) runs as management commands scheduled by the
  operator (cron or a systemd timer); there is no in-process scheduler. See `docs/DEVELOPMENT.md`.
- Exports are generated synchronously in the request; very large reports are bounded by request
  timeouts.
- Regulatory content: a baseline dataset (instruments, CNA factors, transition rules) is bundled,
  pending validation and loaded only on request. Quality processes (`quality_processes`) and
  `EvaluationModel` pin the framework version they use; the applicability engine reports, but
  never changes, a pin.
- Most frontend screens are list/create views per module (search, sorting, pagination, key actions), with
  detail screens for quality processes, evaluations and indicators. The home page shows scoped
  counts only; there are no institution-wide analytical dashboards. Exports (PDF/XLSX/CSV) exist
  per quality process and master table, not as institution-wide reports. Some feature
  panels still use native form controls themed with Carbon tokens rather than Carbon components.
