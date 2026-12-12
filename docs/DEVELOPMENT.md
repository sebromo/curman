# Development

## Prerequisites

Python 3.14 · [uv](https://docs.astral.sh/uv/) · Node 24+ and npm · Docker with Compose ·
GNU gettext (`msgfmt`, `xgettext`; e.g. `apt install gettext`).

## Environment configuration

`./scripts/setup-env.sh` copies `.env.example` to `.env` (ignored by Git) with freshly generated
`DJANGO_SECRET_KEY`, `CURMAN_DB_PASSWORD` and `POSTGRES_PASSWORD`. It never overwrites an existing
`.env`. Variables:

| Variable | Purpose |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.development` locally; Compose sets `production` |
| `DJANGO_SECRET_KEY` | ≥ 50 random characters (required in production) |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | explicit hosts/origins (required in production) |
| `CURMAN_DB_NAME/USER/PASSWORD/HOST/PORT` | application database role (not a superuser) |
| `POSTGRES_PASSWORD` | PostgreSQL superuser; only the `db` container receives it |
| `CURMAN_HTTP_PORT`, `CURMAN_PUBLIC_HOST`, `CURMAN_PUBLIC_ORIGIN` | Docker deployment |
| `CURMAN_ALLOW_INSECURE_HTTP` | `true` only for local HTTP trials of the Docker stack |

## Local development

```bash
uv sync                                                        # .venv from uv.lock
(cd frontend && npm ci)
docker compose -f compose.yaml -f compose.dev.yaml up -d db    # localhost:5433
(cd backend && ../.venv/bin/python manage.py compilemessages -l es)
.venv/bin/python backend/manage.py migrate
.venv/bin/python backend/manage.py seed_roles     # default roles (idempotent)
.venv/bin/python backend/manage.py createsuperuser
# optional: load the regulatory baseline (pending validation, nothing is published)
.venv/bin/python backend/manage.py load_regulatory_dataset --actor <username> [--dry-run]
.venv/bin/python backend/manage.py runserver
(cd frontend && npm run dev)       # Vite proxies /api, /admin, /static to :8000
```

The development override creates the application role with `CREATEDB` (pytest needs it for its test
database) and publishes the database on `127.0.0.1:5433` only. If the database volume already
existed before that override was used, remove it (`docker compose down -v`) to re-run the init script.

## Checks

`./scripts/check.sh` runs everything. Individually:

```bash
.venv/bin/ruff check backend && .venv/bin/ruff format --check backend
(cd backend && ../.venv/bin/mypy .)
.venv/bin/python -m pytest
(cd frontend && npm run check)     # tsc, ESLint, Prettier, Vitest
```

Backend tests need PostgreSQL (the dev database above) and compiled messages. After changing API
views or serializers run `./scripts/generate-api-types.sh` and commit the results.

## Dependencies

Python: edit `pyproject.toml`, run `uv lock`, commit `uv.lock`. Frontend: `npm install <pkg>` and
commit `package-lock.json`. TypeScript is pinned to `~6.0.3` because `typescript-eslint` does not
yet support 7; `openapi-typescript` needs the `overrides` entry in `package.json` for the same reason.

## Docker deployment

```bash
./scripts/setup-env.sh
# edit .env: CURMAN_PUBLIC_HOST (e.g. curman.example.edu.co) and CURMAN_PUBLIC_ORIGIN (https://…)
docker compose up -d --build
docker compose run --rm app python manage.py createsuperuser
docker compose run --rm app python manage.py load_regulatory_dataset --actor <username>
```

`docker compose up` first runs the `migrate` service (explicit, one-shot: `migrate` + `seed_roles`), then `app`, then `web`.
The regulatory dataset is never loaded automatically: an operator runs `load_regulatory_dataset`
explicitly, naming the responsible user (who needs `regulatory_framework.import_dataset`).
Nginx listens on `CURMAN_HTTP_PORT` (default 8090). Terminate TLS in an institutional reverse proxy
in front of it (forwarding `X-Forwarded-Proto: https`); production settings redirect plain HTTP and
set secure cookies. For a local trial over plain HTTP only:
`CURMAN_ALLOW_INSECURE_HTTP=true docker compose up -d --build`.

The Django admin at `/admin/` is the temporary interface for managing regulatory data until the
dedicated administration screens exist. Restrict network access to it as institutional policy requires.

Backup/restore procedures and scripts are not implemented yet. Back up the `db_data` and
`private_files` volumes together once evidence storage exists.

## Known limitations

- CSRF failures return Django's HTML 403 page rather than a JSON error.
- Login throttling uses Django's in-process cache (per worker); a shared cache is a future decision.
- Logs carry a request id but are not structured JSON.
