# Development

## Prerequisites

Python 3.14 · [uv](https://docs.astral.sh/uv/) · Node 24+ and npm · Docker with Compose.

GNU gettext (`msgfmt`, `xgettext`) is optional. It is needed only to extract new strings
(`makemessages`) or to compile the Spanish catalogue on your machine. CI always compiles and checks
the catalogues (`translations.yml`), and the Docker build compiles them in its builder stage; the
runtime image does not contain gettext. Without gettext, `scripts/check.sh` says so and runs every
other gate. To run the development server in Spanish without gettext, copy the compiled catalogue
from a built backend image (it reflects the `.po` at the time the image was built):

```bash
docker compose build app
id=$(docker create curman-app:local) && \
  docker cp "$id:/app/backend/locale/es/LC_MESSAGES/django.mo" backend/locale/es/LC_MESSAGES/ && \
  docker rm "$id"
```

## Environment configuration

`./scripts/setup-env.sh` copies `.env.example` to `.env` (ignored by Git) with freshly generated
`DJANGO_SECRET_KEY`, `CURMAN_DB_PASSWORD` and `POSTGRES_PASSWORD`. It never overwrites an existing
`.env`; normally only the public host/origin need to be changed. Variables:

| Variable | Purpose |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.development` locally; Compose sets `production` |
| `DJANGO_SECRET_KEY` | ≥ 50 random characters (required in production) |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | explicit hosts/origins (required in production) |
| `CURMAN_DB_PASSWORD` | Generated password for the least-privilege application role |
| `POSTGRES_PASSWORD` | Generated PostgreSQL administration password for database initialization |
| `CURMAN_DB_HOST/PORT` | Local development connection (Docker uses its internal `db:5432`) |
| `CURMAN_HTTP_PORT`, `CURMAN_PUBLIC_HOST`, `CURMAN_PUBLIC_ORIGIN` | Docker deployment |
| `CURMAN_ALLOW_INSECURE_HTTP` | `true` only for local HTTP trials of the Docker stack |
| `CURMAN_TIME_ZONE` | Django's configured time zone (default `UTC`) |
| `CURMAN_EMAIL_*`, `CURMAN_ACCOUNT_INVITATION_SECONDS` | Optional outgoing e-mail (password reset, activation links) and link validity |
| `CURMAN_OIDC_PROVIDERS`, `CURMAN_OIDC_<CODE>_*` | Optional institutional sign-in (OpenID Connect); see below |

### Institutional sign-in (OpenID Connect)

CurMan can let people sign in with the institution's identity provider (Keycloak, Microsoft Entra
ID, Google Workspace or any OpenID Connect provider with discovery). It is a client only, and it
never creates accounts: people and their accounts are still created in Institution › People.

1. Register a confidential client at the provider with the authorization-code flow and PKCE, and
   the redirect URI `<CURMAN_PUBLIC_ORIGIN>/api/v1/auth/oidc/<code>/callback/`.
2. Set `CURMAN_OIDC_PROVIDERS=<code>` and, for that code, at least `CURMAN_OIDC_<CODE>_ISSUER`,
   `_CLIENT_ID` and `_CLIENT_SECRET` (all variables are listed in `.env.example`). Production
   refuses to start with an incomplete or non-`https` configuration.
3. Check it: `python manage.py check_oidc_providers` (fetches discovery and keys; the client
   secret is never printed).
4. Bind identities: each person links their own from *My account*, activates a new account with
   the provider, or an administrator registers the subject (`sub`) from Administration ›
   User accounts. A sign-in with an identity that is not bound is refused, even if its e-mail
   matches a person.

### Identity maintenance commands

| Command | Purpose |
| --- | --- |
| `reconcile_identities` | Reports accounts without a person and people sharing an e-mail; links one explicitly with `--link USER_ID PERSON_ID --actor SUPERUSER` (never automatic) |
| `issue_activation_link <e-mail>` | Prints a new activation link for a pending account when e-mail is unavailable (hand it over through a secure channel; previous links stop working) |
| `check_oidc_providers` | Verifies the configured providers' discovery documents and keys |

Upgrading an existing installation: migration `organization 0004` adopts the active
`UserPersonLink` records as `Person.user` and lower-cases person e-mails. It stops, naming the
records, if two people share an e-mail or a linked person has no e-mail; correct them (Institution
› People) and run `migrate` again. Accounts without a person can be listed and registered after
the migration (Institution › People, or `reconcile_identities`).

## Local development

```bash
uv sync                                                        # .venv from uv.lock
(cd frontend && npm ci)
docker compose -f compose.yaml -f compose.dev.yaml up -d db db-init  # localhost:5433
(cd backend && ../.venv/bin/python manage.py compilemessages -l es)  # needs gettext, see above
.venv/bin/python backend/manage.py migrate
.venv/bin/python backend/manage.py seed_roles     # default roles (idempotent)
.venv/bin/python backend/manage.py createsuperuser
# optional: load the regulatory baseline (pending validation, nothing is published)
.venv/bin/python backend/manage.py load_regulatory_dataset --actor <username> [--dry-run]
.venv/bin/python backend/manage.py runserver
(cd frontend && npm run dev)       # Vite proxies /api/, /admin/, /static/ to :8000
```

The development override grants `CREATEDB` to the application role (pytest needs it for its test
database) and publishes the database on `127.0.0.1:5433` only. The `db-init` service safely
reconciles the application role and database on an existing volume; never remove a database volume
to repair credentials.

## Checks

`./scripts/check.sh` runs everything: Django system check, migrations check, ruff, mypy, pytest,
OpenAPI freshness, frontend typecheck/ESLint/Prettier/Vitest, a production build, and
`docker compose config` validation (skipped when Docker is unavailable). Individually:

```bash
.venv/bin/ruff check backend && .venv/bin/ruff format --check backend
(cd backend && ../.venv/bin/mypy .)
.venv/bin/python -m pytest
(cd frontend && npm run check)     # tsc, ESLint, Prettier, Vitest
```

Browser end-to-end tests (Playwright) are not part of `check.sh`; run them with
`cd frontend && npm run test:e2e` against the development PostgreSQL. They recreate their own
`curman_e2e` database and never touch `curman`; see `docs/E2E-SCENARIOS.md`.

Backend tests need PostgreSQL (the dev database above) and compiled messages. After changing API
views or serializers run `./scripts/generate-api-types.sh` and commit the results.

## Dependencies

Python: edit `pyproject.toml`, run `uv lock`, commit `uv.lock`. Frontend: `npm install <pkg>` and
commit `package-lock.json`. TypeScript is pinned to `~6.0.3` because `typescript-eslint` does not
yet support 7; `openapi-typescript` needs the `overrides` entry in `package.json` for the same reason.

IBM Carbon packages declare a `postinstall` script that runs the IBM telemetry collector
(`@ibm/telemetry-js`). The collector only collects when it detects a CI system or a container
(which includes `docker build`), and does nothing when `IBM_TELEMETRY_DISABLED=true`. CurMan sets
that variable in `frontend/Dockerfile`; set it in CI as well. It never runs in the browser bundle.
See [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md).

## Docker deployment

Requirements on the server: Docker Engine with the Compose and Buildx plugins.

```bash
./install.sh                    # first install: questions, build, start, first administrator
git pull && ./install.sh update # later versions: rebuild, migrate, restart
./install.sh status | logs [service] | stop | start | restart | admin
docker compose exec app python manage.py load_regulatory_dataset --actor <username>
```

The installer asks for the public address (for example `https://quality.example.edu`), the port
and the time zone, and writes `.env` from `.env.example` with generated secrets; it never
overwrites an existing `.env`. For an unattended install, set `CURMAN_PUBLIC_ORIGIN` (and
optionally `CURMAN_HTTP_PORT`, `CURMAN_TIME_ZONE`, `CURMAN_ADMIN_USERNAME`, `CURMAN_ADMIN_EMAIL`,
`CURMAN_ADMIN_PASSWORD`) and run it with no terminal. An `http://` address turns on
`CURMAN_ALLOW_INSECURE_HTTP` for a local trial only.

**Nothing is left behind by the build.** Plain `docker compose build` keeps about 2 GB of build
cache (the Node stage with `node_modules`, the Python build stage, base images used only to
build) and every rebuild leaves the previous images behind. The installer instead builds on a
temporary `docker-container` builder named `curman-install` and removes it, with its whole cache,
as soon as the images are loaded; it also removes the BuildKit image if it had to pull it, the
images an update replaced. Build caches of other projects on
the same host are never touched. What stays is what runs: the `curman-app` and `curman-web`
images, `postgres`, and the `db_data` and `private_files` volumes. `./install.sh cleanup` removes
a builder left by an interrupted run. Cache left by earlier manual builds lives in Docker's shared
default builder; remove it with `docker builder prune` only if no other project on the host needs
its cache. Behind a TLS-inspecting proxy, give the builder a BuildKit image that trusts the
proxy's CA (`CURMAN_BUILDKIT_IMAGE`) and any proxy settings (`CURMAN_BUILDER_OPTS`, extra
`docker buildx create` options such as `--driver-opt env.HTTPS_PROXY=...`).

Developers can still use `docker compose up -d --build` directly; it keeps the build cache so
rebuilds are fast.

Compose starts PostgreSQL, runs the idempotent `db-init` role/database reconciliation, then runs the
`migrate` service (`migrate` + `seed_roles`) before `app` and `web`. The two database passwords are
generated automatically and should not be edited or configured separately. On a reused volume,
`db-init` alters only the application role password/permissions and creates the expected database
if absent; it never drops or resets data. If a password was changed in `.env`, rerun
`docker compose run --rm db-init` before starting the application.

Create the first administrator interactively with Django `createsuperuser` (username, e-mail and
password); there is no public administrator registration. After signing in, configure the
organization's profile and branding, create its unit types, then add its organizational units.
The bundled Colombian regulatory baseline is reference data, is never loaded automatically, and
must be institutionally and legally validated before use. An operator may explicitly run
`load_regulatory_dataset` as an authorized administrator.
Nginx listens on `CURMAN_HTTP_PORT` (default 8090). Terminate TLS in an institutional reverse proxy
in front of it (forwarding `X-Forwarded-Proto: https`); production settings redirect plain HTTP and
set secure cookies. For a local trial over plain HTTP only, install with an `http://` address (the installer then sets
`CURMAN_ALLOW_INSECURE_HTTP=true`).

The Django admin at `/admin/` exists only in development (`DEBUG`). Production neither routes it
in Django nor proxies it in Nginx, because its login does not go through the API's lockout and
throttles; superusers use `manage.py` for emergencies.

Throttles identify clients by the address the nearest trusted proxy appended to
`X-Forwarded-For`. `CURMAN_NUM_PROXIES` (default `1`, the bundled Nginx) counts the proxies that
append to that header; add one for each institutional proxy or load balancer in front of Nginx.

`WEB_CONCURRENCY` (default 3) sets the gunicorn workers. `CURMAN_DB_STATEMENT_TIMEOUT_MS`
(default 30000 in Compose) stops any single query of a request after that long, so a heavy
dataset view or report cannot hold a worker; the `migrate` service runs without the limit.

## Scheduled jobs

Background work is plain management commands; schedule them with the host's cron or a systemd
timer (no broker or worker service is needed). Run them in the `app` container:

```cron
# Daily at 06:00: deadline/overdue reminders (idempotent) and pending notification e-mails
0 6 * * *   cd /opt/curman && docker compose exec -T app python manage.py send_reminders
# Every 15 minutes: deliver notification e-mails (failed ones are retried up to three times)
*/15 * * * * cd /opt/curman && docker compose exec -T app python manage.py send_notification_emails
```

E-mail is optional: without `CURMAN_EMAIL_HOST` notifications stay in the application only.

## Monitoring

CurMan adds no monitoring service; it gives the institution's monitoring three things to use.

- **Health endpoints**: `/api/health/` (the process answers) and `/api/health/ready/` (the
  database answers), unauthenticated, for a load balancer or an uptime check.
- **Operations check**: `manage.py ops_check` checks that the database is reachable and every
  migration applied, that no notification e-mail has been pending for more than an hour (the
  e-mail job is not running or the mail server refuses it) and none failed in the last day, that
  private storage is writable with enough free space, and that production settings are in use.
  It prints one line per check (`--json` for one document) and exits 1 when a check fails, or 2
  with `--strict` when one only warns. Run it from cron and alert on the exit code, together with
  the backup-age check (`verify-backup.sh --max-age-hours`):

  ```cron
  */10 * * * * cd /opt/curman && docker compose exec -T app python manage.py ops_check || <alert command>
  ```

- **Errors and logs**: with `CURMAN_ADMINS` and outgoing e-mail set, every server error (HTTP 500)
  is e-mailed to those addresses as plain text: traceback and request path, without local
  variables, cookies or credentials. `CURMAN_LOG_FORMAT=json` writes one JSON object per log line
  (time, level, logger, request id, message) for a log collector; every response carries the
  same `X-Request-ID`.

Metrics dashboards (request rates, latency) are not built in; Nginx access logs carry the timing
if the institution wants them.

## Load testing

`scripts/load-stack.sh [--scale N]` serves CurMan as production runs it (gunicorn, production
settings, DEBUG off) on a disposable `curman_load` database filled with synthetic data
(`backend/tests_load/seed.py`; scale 1 is 10 faculties, 92 accounts, 120 processes, 8 640
requirements, 3 600 evidence items, 960 indicator results, 50 000 audit records). Then
`scripts/load-test.py --users N --duration S` signs in N accounts and runs them as virtual users
over the most used screens with a pause between requests, prints latency percentiles per endpoint,
and checks that the same new indicator result submitted at once from 20 sessions is created once
and refused cleanly the other times. It exits non-zero above the p95 or error-rate limits
(defaults 1 s and 1 %, to be replaced by the institution's agreed targets).

## Backup and restore

`scripts/backup.sh [DIR]` writes, into `DIR/<project>-<UTC stamp>/` (default `./backups`, ignored
by Git), a `pg_dump` custom-format database dump, a tarball of the private evidence volume, a
manifest (commit, PostgreSQL version, latest migrations) and SHA-256 checksums. It only reads
from the running deployment. Backups contain personal data: encrypt them, keep a copy off the
host, restrict access and apply the institution's retention policy. Each backup is verified
right after it is written (below); a backup that fails verification makes the script exit non-zero.

`scripts/verify-backup.sh BACKUP_DIR [--max-age-hours N]` checks a backup without touching any
deployment: the expected files and exactly those are covered by `SHA256SUMS`, every checksum
matches, the manifest is complete, the dump is a custom-format archive `pg_restore` can list, the
private-files tarball is readable, and every stored file the database references (evidence
versions, regulatory source documents) is present in the tarball. `--max-age-hours` turns it into
a backup-age check for the institution's scheduler or monitoring (exit 1 when the newest backup is
older). It uses a local `pg_restore` that can read the dump, or `CURMAN_PG_RESTORE`, or a
throwaway `postgres:18-alpine` container without network. Run it on the off-host copy too: a
backup is only known to be intact where it was verified. Passing verification does not prove
recoverability; only a restore drill does.

Recovery point and recovery time objectives (RPO/RTO), backup frequency, encryption, storage
location and retention are institutional decisions; CurMan does not set them. The backup
frequency bounds the achievable RPO, and the restore drill below measures the achievable RTO.

`scripts/restore.sh BACKUP_DIR --confirm <project>` verifies the checksums, loads the dump into a
staging database, then swaps it in. It is non-destructive: the previous database is kept as
`curman_pre_restore_<stamp>` and previous files under `/app/private/.pre-restore-<stamp>/`; delete
them manually after verifying the restored system. It finishes with `docker compose up -d`, so
newer migrations are applied when restoring an older backup.

Both scripts accept `CURMAN_COMPOSE_PROJECT` (default `curman`) and `CURMAN_COMPOSE_FILE`. The
procedure was drilled end to end against an isolated Compose project (`curman-drill`, throwaway
volumes): data created after the backup was gone, pre-backup data and files were back, the
previous database and files were preserved, and the application reported ready. Repeat the drill
periodically on a non-production host.

## Test coverage baseline

Branch coverage (statements and branches) is measured on every `scripts/check.sh` run and in
`quality.yml`. `scripts/coverage-gate.py` compares each **critical module** (access control,
audit, evidence, improvement plans, indicators, quality processes, regulatory framework)
with its floor in `backend/coverage-baseline.json` and fails if one falls below it.
Other modules are measured but never block.

The initial floors were measured on 2026-12-13 (rounded down to 0.1 %). After adding tests, raise
them with `scripts/coverage-gate.py REPORT.json --update` and commit the reviewed diff. Lowering a
floor is a deliberate change that must be justified in review. Coverage is a regression control,
not proof of correctness or academic validity.

## Continuous integration

Four GitHub Actions workflows run on pushes to `main` and on pull requests, plus a reusable one,
`translations.yml`, that `ci.yml` and `quality.yml` call first. None needs secrets
beyond the automatic `GITHUB_TOKEN`, and none deploys or pushes images. Third-party actions are
pinned to commit SHAs; Dependabot (`.github/dependabot.yml`) proposes weekly updates for uv, npm,
GitHub Actions and Docker base images (TypeScript is held at 6.0.x, see `AGENTS.md`).

| Workflow | What it checks |
| --- | --- |
| `translations.yml` | Called by `ci.yml` and `quality.yml`, the only CI job that installs gettext: compiles every catalogue with `compilemessages` (`msgfmt --check-format`, so a broken catalogue fails) and hands the compiled files to the test jobs. |
| `ci.yml` | `scripts/check.sh` against a PostgreSQL 18 service container, with the compiled catalogues from `translations.yml`: the gates every change must pass locally too. A second job, `e2e`, runs the Playwright browser tests in Chromium and uploads the report and traces when they fail. |
| `quality.yml` | Backend branch coverage (summary in the run page, `coverage.xml` artifact) and the coverage baseline of critical modules (below); on pull requests, that no existing migration was modified, renamed or deleted; `actionlint` and `zizmor` on the workflows. |
| `security.yml` | CodeQL (`security-extended`) for Python, TypeScript and the workflows; `pip-audit` on `uv.lock`; `npm audit` (high/critical advisories in production dependencies fail, dev dependencies are reported); gitleaks over the full history; dependency review of new dependencies on pull requests. Also weekly. |
| `containers.yml` | hadolint on both Dockerfiles; builds the production images with Compose, starts the full stack with throwaway secrets and probes it through Nginx (health, SPA fallback, anonymous API refusal, security headers); re-runs `migrate` to prove it is idempotent; `check --deploy` with HTTPS production settings; Trivy scan of both images (fixable high/critical vulnerabilities fail). A second job rehearses an upgrade: it runs the previous release (the pull request's base, or the commit before a push to `main`) with the regulatory baseline loaded, then upgrades it in place as an operator would (same `.env`, volumes and project; build, `migrate`, start) and checks readiness, that the data is intact and `ops_check`. A third job runs `./install.sh` and `./install.sh update` unattended and fails if any build cache, builder, replaced image or stray volume is left; it reports the disk used in the run summary. Also weekly. |

`pip-audit` is a locked dev dependency, so the Python audit also runs locally after `uv sync`:

```bash
uv export --frozen --all-groups --no-hashes --no-emit-project --format requirements-txt > /tmp/req.txt
.venv/bin/pip-audit --strict --disable-pip --no-deps -r /tmp/req.txt
```

Reviewed false positives are recorded in `.gitleaksignore` (by fingerprint) and `.hadolint.yaml`;
add to them only after checking each finding. The `--deploy` check tolerates only
`security.W021` (HSTS preload is an operator opt-in).

## Known limitations

- CSRF failures return Django's HTML 403 page rather than a JSON error.
- Login throttling and the lockout counters use Django's database cache (table `curman_cache`,
  shared by all gunicorn workers, no extra service). Request throttling is therefore global per
  client, not per worker.
- Logs carry a request id but are not structured JSON.
