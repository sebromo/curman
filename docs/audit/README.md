# CurMan repository audit — 2026-12-12

This folder records the actual state of CurMan, established by inspecting the repository and
running it. Phase I (this audit) was read-only. Phase II, the CurMan Design System based on IBM
Carbon, came afterwards and is documented in [`../DESIGN-SYSTEM.md`](../DESIGN-SYSTEM.md). These
audit files describe the state **before** Phase II, except the "Phase II update" sections, which
are labelled as such.

| Document | Contents |
| --- | --- |
| This file | A. Executive audit report |
| [MODULES-AUDIT.md](MODULES-AUDIT.md) | B. Module-by-module audit |
| [TRACEABILITY-MATRIX.md](TRACEABILITY-MATRIX.md) | C. Requirements traceability matrix |
| [TECHNICAL-DEBT.md](TECHNICAL-DEBT.md) | D. Technical debt register |
| [ROADMAP.md](ROADMAP.md) | E. Prioritized recovery roadmap (updated after Phase II) |
| [DESIGN-SYSTEM-AUDIT.md](DESIGN-SYSTEM-AUDIT.md) | F. Design system audit |
| [VERIFICATION.md](VERIFICATION.md) | G. Verification report (commands and results) |
| [NEXT-IMPLEMENTATION-PROMPT.md](NEXT-IMPLEMENTATION-PROMPT.md) | H. Next implementation prompt (not executed) |

Evidence labels: **VERIFIED** (executed or read in the code), **PARTIALLY VERIFIED**, **NOT
VERIFIED**, **ASSUMPTION**, **BLOCKED**.

## Repository state at the start of the audit (VERIFIED)

- Branch `dev1` at `a46b2d1`, identical to `main` and `origin/main`, 15 commits in total.
  `git stash` is empty and there are no other branches or worktrees.
- **Uncommitted, unfinished work** was present. It was preserved, never reverted, and backed up
  outside the repository before the audit started. It is the curriculum and learning-outcomes
  batch an earlier agent session left unfinished:
  - Modified: `backend/apps/curriculum/urls.py` (gettext for three API messages),
    `backend/apps/learning_outcomes/urls.py` (typed report serializers, unpaginated
    traceability, two new filters), `backend/locale/es/LC_MESSAGES/django.po` (13 new
    translations), `frontend/src/app/features.ts`, `frontend/src/features/curriculum/CurriculumPage.tsx`
    (courses, reviews, new-draft and compare workflows), locale files, `frontend/src/styles/app.css`,
    `frontend/src/shared/i18n/index.ts`, and regenerated `openapi/schema.yaml` and `schema.d.ts`.
  - Untracked: `frontend/src/features/learning-outcomes/` (page, reports, test, API) and
    `frontend/src/locales/{es,en}/outcomes.json`.
  - State: the frontend checks pass. The OpenAPI freshness check fails because the backend
    filters changed after the schema was last generated (see VERIFICATION.md).
- **Previous instructions available to this audit:**
  - `AGENTS.md`.
  - The "MASTER DEVELOPMENT MANDATE" (sections 1–32), recovered from the earlier agent session's
    transcript on this machine.
  - The Spanish "Rediseño funcional" specification prompt (the brief given to the agent that
    produced `dev1`).
  - This audit/Carbon instruction.

  Earlier conversations from other agents (Copilot) are **not available**. Their requirements
  are reconstructed only from commit messages and documentation.

## A. Executive audit report

### Overall maturity

CurMan is a **well-structured modular monolith with a solid, tested backend and a thin,
generic frontend**. The backend has:

- 13 Django apps and 67 models;
- 192 API routes under `/api/v1/`;
- 273 passing PostgreSQL tests;
- strict mypy and ruff, both clean.

It enforces scope-based authorization, immutability of published and closed records, and
append-only histories. The frontend is functional but mostly made of the generic `ResourceList`
list/create widget: 14 of 23 feature screens use it. There are almost no detail views,
dashboards or guided workflows, and there is no design system.

Maturity by layer:

| Layer | Assessment |
| --- | --- |
| Backend domain and API | Good. Coherent, transactional, scoped, tested. |
| Frontend workflows | Partial. CRUD lists plus a few detailed screens (quality process, evaluation scoring, indicators). |
| Visual/UX | Low. Ad-hoc 338-line stylesheet, no tokens beyond 9 CSS variables, no layout shell, broken mobile navigation. |
| Operations | Partial. Compose stack hardened. No CI, no backup/restore scripts, no CSP. |
| Documentation | Partial. Detailed per module, but `ARCHITECTURE.md` contradicts `MODULES.md`. |

### Implemented capabilities (VERIFIED: code read and tests executed)

- **Identity and security:** identity, scoped role assignments with escalation guards, lockout,
  password reset.
- **Audit and module registry:** append-only audit with a database trigger, and a module registry
  with dependency checks.
- **Organization:** configurable unit types and hierarchy, people, committees, explicit
  user↔person links, institution profile and branding, academic periods.
- **Regulatory framework:** instruments with provenance and legal status, versioned frameworks
  and nodes, an applicability engine with recorded resolutions, and a dataset importer. The
  baseline is bundled, pending validation.
- **Evidence:** immutable file versions with structural content inspection, verification with
  review history, links and reuse listing.
- **Evaluation engine:** versioned models, weighted criteria, scale levels, result bands,
  assignments, immutable calculation snapshots.
- **Curriculum and learning outcomes:**
  - Programs and immutable published versions, courses, comparison, reviews.
  - RAP/RAA, mappings, assessments, coverage, achievement and traceability reports.
- **Improvement plans:** plans, actions, progress history, verification that requires evidence,
  overdue selector.
- **Quality processes:** self-evaluation, CNA and MEN processes with a guarded lifecycle,
  requirements from the pinned framework, findings, readiness, dossier, external decisions, and
  finding → plan traceability.
- **Indicators:** versioned definitions, observations with append-only revisions.

### Incomplete or missing capabilities (VERIFIED by search and code reading)

- **Missing modules:** surveys and participation instruments; dashboards; reports and exports
  (PDF/XLSX); notifications; meetings, minutes and activity schedules; master tables (*cuadros
  maestros*); data imports for indicators; SIS/LMS integration; a historical comparison view.
- **Incorrect for the academic domain:**
  - The evaluation engine keeps **one score per criterion per evaluation**
    (`evaluation_engine.EvaluationScore`, unique `(evaluation, criterion)`). Individual evaluator
    valuations cannot coexist with a committee decision, and deliberation and consensus are not
    represented.
  - Improvement-action `verified` merges "executed with evidence" and "effective". There is no
    baseline/target/effectiveness result.
- **Partial:**
  - Findings link to one requirement only.
  - Indicators are not linked to framework nodes, findings or actions.
  - Evidence has no *requested* or *outdated* states and no request workflow.
- **The home page is not a work dashboard.** It shows a service-status card and a sample of
  locale formatting with hard-coded values (`frontend/src/features/home/HomePage.tsx:12-17`).

### Critical problems

1. **Security (VERIFIED):** the SPA shell is served without `X-Frame-Options`, `nosniff` or
   `Referrer-Policy`. The Nginx `add_header` in `location /` and `location /assets/` cancels the
   server-level headers. No Content-Security-Policy exists.
2. **UX (VERIFIED in a 390 px viewport):** the header navigation overflows. Modules after
   "Indicadores" cannot be reached on phones.
3. **i18n (VERIFIED visually):** regulatory instrument citations show English type codes
   ("agreement", "decree") in Spanish, because `RegulatoryInstrument.__str__` uses the raw code
   (`backend/apps/regulatory_framework/models.py:214`).
4. **Development environment (VERIFIED):**
   - `CONN_MAX_AGE=60` leaks a PostgreSQL connection for every request thread of `runserver`. 100
     connections were exhausted while loading 11 pages, producing HTTP 500s.
   - The Vite proxy prefix `/admin` captures the SPA route `/administration`, which returns 404
     in development.
5. **Domain integrity:** individual valuations and committee decisions are not distinguishable
   (see above).

### Architectural condition

Good. Module boundaries are respected: cross-module writes go through services, foreign keys are
`PROTECT`, and there are no signals for business logic. Weak points:

- `common/` is small, as intended.
- Several report endpoints in older modules return untyped `{"type": "object"}` schemas.
- `ResourceList` concentrates all list/form UI behaviour.
- There is no shared detail, dialog or notification component.

### Security observations

- Backend authorization is consistently enforced through `ScopedViewSet` (module state,
  permission, unit scope), with 31 access-control tests.
- `AllowAny` is used only for health, session, login, password reset and public institution
  branding (VERIFIED in `common/views.py`, `identity/views.py`, `access_control/account_views.py`
  and `organization/views.py`).
- Evidence downloads go through an authorized `FileResponse`.
- Risks: missing CSP and frame protection on the SPA (confirmed). The audit trail is not
  cryptographically protected (documented limitation).

### Testing status

- Backend: 273 tests pass.
- Frontend: 93 tests pass in 15 files.
- Typecheck, ESLint and Prettier: clean.
- Production build: succeeds.
- OpenAPI freshness: fails, because of the uncommitted work.
- Not executed during Phase I: Docker image builds (deferred to Phase II verification). No CI
  exists, and there are no end-to-end browser tests in the repository.

## Phase II update

Phase II implemented the CurMan Design System on IBM Carbon and fixed the audit findings that were
in its scope. Nothing was committed, pushed or deployed.

- **Design system** (`frontend/src/design-system/`, documented in
  [`../DESIGN-SYSTEM.md`](../DESIGN-SYSTEM.md)): CurMan theme over Carbon g10; tokens; Carbon UI
  Shell with grouped, responsive navigation; `PageHeader`, `Section`, `StatusTag`, `KpiTile`,
  `Notice`, `LoadingState`, `EmptyState` and `ConfirmDialog`; accessible institution colour.
  `frontend/src/styles/app.css` was removed and its rules ported.
- **Integrated into the real application.** `ResourceList`, which every module uses, is on
  Carbon: data table, pagination, modal creation form, field-level server errors, translated
  required-field checks, and confirmation for publish, close and retire. Every module page has a
  `PageHeader`. Statuses are `StatusTag`s; this also fixed improvement-plan statuses and origins
  that were shown as raw codes. The sign-in and password pages use Carbon inputs. The improvement
  summary uses KPI tiles.
- **Home (TD15):** sample formatting values removed; scoped KPI tiles from existing endpoints.
- **Fixed:**
  - TD01 / P0-1: headers and CSP;
  - TD02 and TD03: development environment;
  - TD04: translated instrument types in citations;
  - TD06: mobile navigation;
  - TD11: architecture-document contradictions;
  - TD16: stronger `check.sh`.
- **Not done:**
  - some feature panels still use native controls themed with Carbon tokens;
  - no table sorting;
  - no charts;
  - P1 domain work (valuations and judgment, activities, evidence requests, surveys, CI and
    backups) is unchanged. See [ROADMAP.md](ROADMAP.md) and
    [NEXT-IMPLEMENTATION-PROMPT.md](NEXT-IMPLEMENTATION-PROMPT.md).
- Verification: [VERIFICATION.md](VERIFICATION.md#phase-ii-carbon-design-system-and-fixes-2026-12-12).

