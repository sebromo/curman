# CurMan

Organization-agnostic academic quality-management platform for higher-education organizations.
The Colombian CNA/MEN regulatory baseline is reusable reference data; each organization configures
its own institutional profile, branding, unit types and organizational hierarchy.

> **Status: early skeleton.** Implemented: platform foundation, audit, module registry,
> organization/personnel, role-based scoped authorization, evidence, evaluation engine,
> curriculum, learning outcomes and improvement plans (backend + generic frontend screens).
> **Not** implemented: regulatory content, accreditation/registration/self-evaluation processes,
> indicators, integrations, reporting. See [`docs/MODULES.md`](docs/MODULES.md) and the
> known limitations in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Stack

Django 6.1 · Django REST Framework · PostgreSQL 18 · React 19 · TypeScript · Vite ·
Docker Compose · Nginx. A modular monolith with no extra infrastructure.

## Quick start (development)

Requirements: Python 3.14, [uv](https://docs.astral.sh/uv/), Node 24+, Docker. GNU gettext is
optional (see `docs/DEVELOPMENT.md`).

```bash
./scripts/setup-env.sh                      # creates .env with generated secrets
uv sync                                     # Python environment in .venv
(cd frontend && npm ci)                     # frontend dependencies
docker compose -f compose.yaml -f compose.dev.yaml up -d db db-init  # PostgreSQL on localhost:5433
(cd backend && ../.venv/bin/python manage.py compilemessages -l es)
.venv/bin/python backend/manage.py migrate
.venv/bin/python backend/manage.py seed_roles
.venv/bin/python backend/manage.py createsuperuser
.venv/bin/python backend/manage.py runserver     # API on :8000
(cd frontend && npm run dev)                     # UI on :5173
```

Open <http://localhost:5173>. The interface starts in Spanish; use the language selector to switch
to English.

## Quality checks

```bash
./scripts/check.sh
```

Runs migrations check, ruff, mypy, pytest (PostgreSQL), OpenAPI freshness, TypeScript, ESLint,
Prettier and Vitest.

## Install (Docker)

Requirements: Docker Engine with the Compose and Buildx plugins. Nothing else on the host.

```bash
git clone https://github.com/sebromo/curman.git && cd curman
./install.sh            # asks the public address, port and time zone; builds, starts, creates the admin
```

`install.sh` generates `.env` with the secrets, builds the images, runs the database setup and
migrations, waits for the health checks and creates the first administrator. The build runs on a
temporary builder that is deleted afterwards with its cache, so only the running images and the
data volumes stay on disk. Later: `git pull && ./install.sh update`; also `start`, `stop`,
`status`, `logs` and `admin` (`./install.sh help`).

Keep the generated database passwords in `.env` unchanged: `db-init` synchronizes the application
role into a fresh or existing volume without deleting data. There is no public registration flow;
configure the organization's profile and unit types after signing in.

See [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for details, including HTTPS expectations.

## Documentation

- [`AGENTS.md`](AGENTS.md) — instructions for AI coding agents (authoritative)
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — architecture and conventions
- [`docs/MODULES.md`](docs/MODULES.md) — module inventory and dependency rules
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — environment, commands, workflow
- [`docs/I18N.md`](docs/I18N.md) — Spanish/English internationalization
- [`docs/REGULATORY-FRAMEWORK.md`](docs/REGULATORY-FRAMEWORK.md) — regulatory versioning design

Engineering documentation is written in English; the application's primary interface language is
Spanish.
