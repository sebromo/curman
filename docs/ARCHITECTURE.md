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
    identity/              custom User, session auth API, language preference
    regulatory_framework/  data model foundations + publication services
  locale/es/       Spanish message catalog (.po committed, .mo built)
frontend/src/
  app/             routing, layout, language switcher
  shared/          API client, generated API types, i18n and formatting
  features/        identity (login), home
  locales/{es,en}/ translation resources, one JSON file per module
docker/            Nginx config, PostgreSQL init script
openapi/schema.yaml   generated API contract
```

Further modules from the product definition (organization, access control, module registry,
audit, evidence, evaluation engine, …) will be added as `backend/apps/<module>/` following
[`MODULES.md`](MODULES.md). Their folders are not created until they are implemented.

## Request flow

Browser → Nginx (static SPA; proxies `/api`, `/admin`, `/static`) → gunicorn/Django → PostgreSQL.
The SPA and API share one origin, so authentication is Django's **session cookie with CSRF
protection** (no JWT). The SPA reads the `csrftoken` cookie and sends `X-CSRFToken` on unsafe
requests; login itself is CSRF-protected.

## Backend conventions

- `ATOMIC_REQUESTS=True`: each API request is one transaction (health endpoints opt out).
- Writes are explicit service functions (`services.py`) that use `transaction.atomic` and
  `select_for_update`. Reads that grow complex go in `selectors.py`.
- Authorization is Django permissions today (e.g. `publish_frameworkversion`); the scoped,
  organization-aware authorization framework is a later phase and not yet implemented.
- Database integrity: unique/check constraints plus `PROTECT` foreign keys. Historical records are
  protected from modification at the model layer in addition to constraints.
- API contract: drf-spectacular produces `openapi/schema.yaml`; `openapi-typescript` generates
  `frontend/src/shared/api/schema.d.ts`. `scripts/check.sh` fails if the schema is stale.
  `/api/v1/schema/` is served to administrators only.

## Frontend conventions

Feature folders own screens and API calls; `shared/` has only reusable pieces. Routes are
lazy-loaded. All text comes from translation keys and all value formatting from
`shared/i18n/format.ts`. Strict TypeScript, ESLint with `i18next/no-literal-string`.

## Deployment

`compose.yaml`: `db` (PostgreSQL 18, volume `db_data`), `migrate` (one-shot `manage.py migrate`,
run on every `up`), `app` (gunicorn, non-root, volume `private_files` for future evidence files)
and `web` (Nginx, the only published port). `db` is on an internal network with no host or
internet access. The PostgreSQL superuser password stays in the `db` container; the application
connects as an unprivileged role that owns only its database (created once by
`docker/postgres/init/10-create-app-role.sh`).

Production settings validate configuration at startup (strong `DJANGO_SECRET_KEY`, explicit
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, database password) and enable secure
cookies, HSTS and HTTPS redirects unless `CURMAN_ALLOW_INSECURE_HTTP=true` (local trials only).
TLS is expected to terminate at an institutional reverse proxy in front of Nginx that sets
`X-Forwarded-Proto`.

## Not yet implemented (by design for this stage)

Audit trail, organization and personnel, scoped authorization, module registry, evidence storage,
backup scripts, structured logging with correlation IDs, notifications, reporting, and every
functional module. They are described in the product definition but must not be assumed to exist.
