# Release notes

## Unreleased (working tree after `80afe45`)

### Removed
- **Surveys**: the survey engine (versioned questionnaires, invitation links, public answer page,
  results) is gone. CurMan does not run surveys; their results will be entered in the module their
  subject belongs to. Migration `module_registry.0002_remove_surveys_module` drops the survey
  tables, their permissions and role grants, survey notifications, and evidence links to survey
  records; evidence requests and meeting decisions that pointed at a survey keep their text but
  lose that target. Back up the database before applying it.

### Installation
- **`install.sh`**: a guided install (public address, port, time zone, first administrator) that
  generates `.env` without needing Python on the host, builds, starts and waits for health checks;
  plus `update`, `start`, `stop`, `restart`, `status`, `logs` and `admin`. It builds on a
  temporary CurMan-only builder that is deleted with its cache, and removes the images an update
  replaced, so only the running images and the data volumes stay on disk (a plain
  `docker compose build` keeps about 2 GB of build cache). Other projects' caches are untouched.
- `db-init` no longer leaves an anonymous volume behind.

### Operations and go-live criteria
- **Go-live criteria** replace gates A–J in PRODUCTION-READINESS.md: software criteria (met),
  pilot blockers and full-rollout blockers, each with its owner.
- **Operations check**: `manage.py ops_check` (database and migrations, e-mail delivery, private
  storage, settings) exits non-zero for monitoring.
- **Error e-mails** to `CURMAN_ADMINS` (plain text, no local variables) and **JSON logs**
  (`CURMAN_LOG_FORMAT=json`).
- **Load testing**: `scripts/load-stack.sh` (synthetic data, production settings, gunicorn) and
  `scripts/load-test.py` (standard library; latency percentiles and a concurrent-write check).
- **Upgrade rehearsal** in `containers.yml`: the previous release is upgraded in place and checked.

### Indicator alerts, archiving and retention
- **Threshold alerts**: a validated indicator value that reaches the warning or critical threshold
  (read by the definition's direction) is tagged in the trend table and notifies the responsible
  person and the unit's indicator managers (new notification kind *Indicator alert*).
- **Archived processes are read-only** with everything under them, and have their own list.
- **Retention periods** per kind of process, set by the institution (no defaults). CurMan shows
  when they are reached and never deletes anything.
- **Archive package**: a ZIP with the dossier, decisions, evidence files and a checksummed
  manifest, for the institution's records-management system.
- Migrations: `indicators.0004`, `notifications.0003`, `quality_processes.0005` (all additive).

### Issued reports and new format versions
- **Issue a report**: a frozen, read-only copy with its numbers and the view and chart
  definitions behind them, a note, the issuer and the time. Print or export it to XLSX like a
  live report. Issuing needs the new `issue_datasetreport` permission (quality coordinators
  have it).
- **Copy a view to the current version** of its format, with its charts and indicator feeds,
  once a newer version is published.

### Security and reliability (code review, 2026-12-14)
- Login and password-reset throttles key on the address the trusted proxy saw
  (`CURMAN_NUM_PROXIES`, default 1), so a forged `X-Forwarded-For` no longer resets them.
- The Django admin is no longer routed or proxied in production.
- Django's own responses carry a Content-Security-Policy that allows nothing.
- Indicator feeds refuse a push that would record a partial figure (the view reads units the
  pusher cannot see) or two rows for the same period and unit, and need the indicators module.
- Views read impossible dates and non-whole numbers in integer columns as empty instead of
  failing; decimal entry refuses NaN and Infinity.
- Report blocks are reordered in one transaction; a report runs each view once.
- Requests get a database statement timeout (`CURMAN_DB_STATEMENT_TIMEOUT_MS`, 30 s in Compose)
  and gunicorn workers come from `WEB_CONCURRENCY`.
- Tables finalized without review show as such; the account list no longer runs queries per
  account.

### Data pipeline (ADR 0004)
- **Import** into master tables from CSV, TXT, JSON or XLSX, with a preview before saving.
- **Views** process a format's rows in PostgreSQL: filter, group, aggregate, derived columns.
- **Charts** on views with Carbon Charts; the indicator trend is a Carbon line chart too.
- **Indicator feeds** push a view's rows into an indicator as observations or revisions; the
  indicator CSV import stays.
- **Reports and dashboards**: ordered text, view tables and charts, run for each reader; print to
  PDF from the browser, or export each table and chart as an XLSX sheet.

### New modules
- **Notifications** (foundational): in-app notifications, per-type preferences, optional e-mail
  delivery (`send_notification_emails`).
- **Governance**: committee meetings, agenda, attendance and quorum, minutes (immutable once
  approved), decisions, commitments with follow-up.
- **My work** (`workspace`): personal dashboard of pending, overdue and upcoming work, plus a
  `send_reminders` command.
- **Surveys**: versioned surveys, conditional questions, single-use invitation links, anonymous
  or identified responses, mandatory data-protection notice, small-group suppression, comparison
  between versions, CSV export.
- **Master tables**: configurable, versioned formats filled per period and unit, with submit and
  approve, and XLSX/CSV export (ADR 0002).

### Identity and accounts (ADR 0003)
- **People and accounts in one place** (Institution › People): the person is the authoritative
  record; creating a person can open their account (username = e-mail), which stays *pending*
  until its owner activates it from a single-use link (stored only as a hash, carried in the URL
  fragment). The list shows positions, the person's status and the account's status; a details
  dialog shows the account, its institutional identities and roles. People can be deactivated
  (with a reason) or deleted only when registered by mistake.
- **Account lifecycle**: pending, active, suspended and deactivated, changed by explicit audited
  operations with a reason; the person's status is separate and also blocks sign-in.
  Administration › User accounts is an account view over the same records (no creation or
  editing of personal data there).
- **Institutional sign-in with OpenID Connect** (optional, environment configuration): PKCE,
  state and nonce, full ID-token validation, identities bound by `(issuer, subject)` through the
  owner, an activation link or an administrator — never by e-mail, and no automatic accounts.
- **E-mail changes** keep the account and its identities and require re-verification of the new
  address (`/verify-email`). Delivery of every e-mailed link is recorded and shown; without
  e-mail the operator issues links with `manage.py issue_activation_link`.
- **Upgrade**: migration `organization 0004` adopts existing account links and stops, naming the
  records, if people share an e-mail. `manage.py reconcile_identities` reports and explicitly
  links accounts without a person. `POST`/`PATCH /api/v1/users/` were removed (accounts are opened
  from their person); account links use `#token=` / `#uid=…&token=…` fragments.

### Sign-in page
- The sign-in, recovery, activation and e-mail verification pages use Carbon's split-screen login
  layout outside the application shell: the form, the institution's logo, the language selector,
  the configured institutional providers and every message on one side; a product presentation
  over a public-domain photograph on the other (a compact banner on tablets and phones). Sign-in
  still asks for the identifier and password together (see `docs/SECURITY.md`).

### Institutional configuration
- **Institution area** (`/institution`): the foundational data in ordered sections (profile, unit
  types, structure, periods, people and positions, committees) with their state, progress and
  the next step; a locked section shows what it needs. The institution profile and academic
  periods moved here from Administration; positions (appointments) and committee members now
  have screens. `/organization` redirects here.
- **Setup status API**: `GET /api/v1/organization/setup-status/`.
- **Forms**: related units, unit types, people, committees, programs (from curriculum versions and
  reviews) and improvement plans (from actions) can be created from the form that needs them;
  required relations with nothing to choose show their prerequisites instead of an unusable
  form. The Home page shows the essential setup until it is complete.
- **Quality-process wizard**: its sources load independently (one the user cannot read no longer
  breaks the wizard), subjects without records cannot be chosen, and missing programs, units or
  procedures are listed with where to configure them.

### Extended modules
- **Quality processes**: snapshots, assessor assignments, individual assessments, deliberation
  with consensus and dissent, formal academic judgments (immutable once approved, corrected by
  new versions), process activities, PDF/XLSX/CSV reports, historical comparison with
  comparability warnings.
- **Evidence**: evidence requests with a correction loop, an event history and notifications.
- **Improvement plans**: measurable objectives, follow-up measurements, effectiveness
  evaluations approved by a second person, and three independent progress dimensions.
- **Indicators**: purpose, direction, baseline, thresholds, framework links, qualitative
  indicators, validation by a second person, trends across definition versions, and CSV import
  with preview.

### Operations
- `scripts/backup.sh` and `scripts/restore.sh` (non-destructive restore, tested in a drill).
- GitHub Actions CI running `scripts/check.sh`.
- Cron examples for scheduled jobs.

### Security
- Spreadsheet formula neutralisation in every CSV/XLSX export.
- `DisabledEmailBackend` when no mail host is configured; `check --deploy` has no errors.
- `view_identified_responses` is never included in seeded or wildcard role grants.

### Upgrade
- New migrations in `evidence`, `improvement_plans`, `indicators`, `quality_processes`,
  `governance`, `notifications`, `surveys` and `master_tables`. The `migrate` service applies them;
  run `seed_roles` (also part of `migrate`) so roles receive the new permissions.
- New Python dependencies: `openpyxl` and `reportlab` (ADR 0001).
- Schedule the two notification commands (see DEVELOPMENT.md).
