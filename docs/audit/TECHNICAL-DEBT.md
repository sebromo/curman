# D. Technical debt register (state before Phase II)

Status on 2026-12-13: see "Status on 2026-12-13" in [ROADMAP.md](ROADMAP.md). Resolved: TD01–TD06,
TD09–TD13, TD15, TD16. Partly: TD07 (no column sorting), TD08 (booleans and dates are formatted
centrally; relation columns showing ids were not re-checked screen by screen), TD14 (11 indicator
tests). Open: TD17 (the trailer is still in `687e78c`).

Each entry gives, in order: what is wrong, where, why it matters, what to do, and what depends on
it.

## TD01 — SPA responses lack security headers; no CSP (VERIFIED)

- **What:** `/` and `/assets/*` responses carry only `Cache-Control`.
- **Where:** `docker/nginx/default.conf`. The `add_header` in a `location` cancels the
  inherited server-level headers.
- **Why it matters:** clickjacking of the authenticated app, and no XSS mitigation layer.
- **What to do:** repeat the headers in every location, or move them to an included snippet. Add
  a CSP compatible with the bundle.
- **Depends on it:** deployment security (R36).

## TD02 — Development DB connection leak (VERIFIED)

- **What:** `CONN_MAX_AGE=60` in `config/settings/base.py:83` applies to the threaded
  `runserver`. 66 idle connections remained after one page tour, and HTTP 500s appeared at 100.
- **What to do:** set `CONN_MAX_AGE = 0` in `development.py`.
- **Depends on it:** local development and manual QA.

## TD03 — Vite proxy captures `/administration` (VERIFIED)

- **What:** `"/admin"` in `frontend/vite.config.ts` matches the SPA route `/administration`.
  Reloading that page in development returns Django's 404.
- **What to do:** use `"^/admin/"` (regex) for the proxy key.
- **Depends on it:** development QA of the administration area.

## TD04 — Untranslated instrument citations (VERIFIED)

- **What:** `RegulatoryInstrument.__str__` (`regulatory_framework/models.py:214`) uses the raw
  `document_type` code.
- **What to do:** use `get_document_type_display()`. Keep the official wording of titles
  unchanged.
- **Depends on it:** every serializer exposing `citation`, `source_label` or `version_label`.

## TD05 — No design system (VERIFIED)

- **What:** one global stylesheet, `frontend/src/styles/app.css` (338 lines, 9 CSS variables).
  Pages hand-style tables, status pills and button rows. The `secondary` class used on buttons
  had no CSS rule until the uncommitted work added one.
- **Why it matters:** inconsistent visuals, no tokens, no reusable feedback components (dialog,
  notification, tag), hard-to-scale UI.
- **What to do:** Phase II (Carbon).
- **Depends on it:** all screens.

## TD06 — Navigation is a flat link row that overflows on small screens (VERIFIED)

- **What:** `app/AppLayout.tsx` renders all module links in the header. At 390 px the modules
  after the fourth are unreachable.
- **What to do:** add a UI shell with a side navigation and a responsive menu (Phase II).

## TD07 — `ResourceList` concentrates list and form behaviour (VERIFIED)

- **What:** `shared/components/ResourceList.tsx` (384 lines) is used by 14 feature files.
- **Gaps:**
  - No sorting.
  - No inline field errors (only one message).
  - No confirmation for row actions.
  - The create form is always expanded inline.
  - Columns render raw values (ids for relations, booleans as "true").
- **What to do:** keep the API and re-implement its rendering with design-system components.
  Add field-level errors, confirmation support and value formatting.
- **Depends on it:** most screens.

## TD08 — Raw values shown to users (VERIFIED in screenshots)

- **What:** relation columns show numeric ids, for example curriculum version `program`.
  Booleans show `true`/`false`, and status codes appear where `render` is missing.
- **What to do:** format booleans and dates centrally in the table. Expose `*_label` fields from
  serializers where ids are shown.

## TD09 — Evaluation scores cannot represent individual valuations (VERIFIED)

- **What:** the unique constraint `eval_score_unique` is on `(evaluation, criterion)`.
- **What to do:** add an individual valuation entity per evaluator, plus a separate
  committee/consensus judgment with an approval workflow. This needs a migration and is P1
  domain work, outside Phase II.
- **Depends on it:** judgments, findings, readiness (R12, R13, R30).

## TD10 — Improvement effectiveness not modelled (VERIFIED)

- **What:** `ActionStatus.VERIFIED` covers both execution and effectiveness, and actions have no
  baseline, target or indicator.
- **What to do:** add measurement fields and a separate effectiveness verification step.

## TD11 — Documentation drift (VERIFIED)

- **What:** `docs/ARCHITECTURE.md` "Known limitations" states that processes and indicators are
  not implemented, while `docs/MODULES.md` documents both as implemented.
- **What to do:** rewrite the limitations from this audit.

## TD12 — Untyped report schemas (VERIFIED)

- **What:** several actions declare `responses={200: {"type": "object"}}`, which forces the
  frontend into unchecked shapes. The uncommitted work fixes it for learning outcomes.
- **What to do:** add response serializers to the remaining report actions (search
  `"type": "object"` under `backend/apps`).

## TD13 — No CI, no backup/restore scripts (VERIFIED)

- **Where:** `.github/workflows/` is absent. `scripts/` has no backup or restore script.
- **What to do:** add a least-privilege workflow running `scripts/check.sh` and the build. Add
  `pg_dump` and media archive scripts, with a restore test.

## TD14 — Low test coverage for indicators (VERIFIED)

- **What:** 5 backend tests for 10 routes, including versioning and revisions.
- **What to do:** add authorization, scope and revision tests.

## TD15 — Home page shows sample data (VERIFIED)

- **What:** `features/home/HomePage.tsx:12-17` shows fixed sample values. This contradicts "no
  fabricated dashboard figures".
- **What to do:** replace it with real, scoped work summaries once the selectors exist. Until
  then, show only real data: service status and links to modules.

## TD16 — `check.sh` gaps (VERIFIED)

- **What:** `check.sh` doesn't run the Django system check, the frontend production build or
  `docker compose config`. It also requires a local gettext installation.
- **What to do:** add these steps.

## TD17 — Mixed author identity and AI trailers in history (VERIFIED)

- **What:** commit `687e78c` contains a `Co-authored-by: Copilot` trailer, against the
  repository's recorded preference.
- **What to do:** removing it requires a history rewrite, which is the owner's decision.
