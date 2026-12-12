# CurMan

Academic quality-management platform for Institución Universitaria Pascual Bravo: regulatory
framework management (CNA/MEN), self-evaluation, accreditation, qualified registration, curriculum
and learning outcomes, evidence, improvement plans, surveys and indicators.

> **Status: early skeleton.** Implemented: platform foundation, audit, module registry,
> organization/personnel, role-based scoped authorization, evidence, evaluation engine,
> curriculum, learning outcomes and improvement plans (backend + generic frontend screens).
> **Not** implemented: regulatory content, accreditation/registration/self-evaluation processes,
> surveys, indicators, integrations, reporting. See [`docs/MODULES.md`](docs/MODULES.md) and the
> known limitations in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Stack

Django 6.1 · Django REST Framework · PostgreSQL 18 · React 19 · TypeScript · Vite ·
Docker Compose · Nginx. A modular monolith with no extra infrastructure.

## Quick start (development)

Requirements: Python 3.14, [uv](https://docs.astral.sh/uv/), Node 24+, Docker, GNU gettext.

```bash
./scripts/setup-env.sh                      # creates .env with generated secrets
uv sync                                     # Python environment in .venv
(cd frontend && npm ci)                     # frontend dependencies
docker compose -f compose.yaml -f compose.dev.yaml up -d db   # PostgreSQL on localhost:5433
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

## Docker deployment

```bash
./scripts/setup-env.sh   # then edit CURMAN_PUBLIC_HOST / CURMAN_PUBLIC_ORIGIN in .env
docker compose up -d --build
docker compose run --rm app python manage.py createsuperuser
```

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
