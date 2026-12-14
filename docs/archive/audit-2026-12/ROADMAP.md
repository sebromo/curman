# E. Prioritized recovery roadmap

The order follows dependencies. Complexity is low, medium or high; no time estimates are given.
The "Status after Phase II" column was added after the design-system implementation. Everything
else reflects the Phase I findings.

## Status on 2026-12-13

The tables below are kept as the audit recorded them. Since then, checked against the code and
`docs/MODULES.md`:

| Items | Status |
| --- | --- |
| P0-2 | Committed (`80afe45`). |
| P1-1 to P1-4, P1-6 | Implemented: judgments and deliberation (`quality_processes`), process activities and `governance` meetings, evidence requests, improvement effectiveness, `surveys`. |
| P1-5 | Implemented as the `workspace` "my work" dashboard; Home keeps scoped counts. |
| P1-7 | Backup/restore scripts drilled; CI workflows pushed, first results not yet reviewed. |
| P2-5 | Implemented: indicator framework links, CSV import, trends and `TrendChart`. |
| P2-6 | Done: the last two untyped actions (`organization` units `tree`, improvement `actions/summary`) have response serializers. |
| P3-2 to P3-5 | Implemented: `master_tables`, PDF/XLSX/CSV exports, `notifications`, historical comparison. |
| P3-6 | Partly: 11 indicator tests (was 5). |
| P3-1 | Open: no Gantt or calendar view. |
| P3-7 | Open: commit `687e78c` still carries a `Co-authored-by: Copilot` trailer. |

## P0 — Critical

| ID | Description | Current status | Expected outcome | Files / modules | Depends on | Steps | Acceptance criteria | Tests | Cx | Status after Phase II |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P0-1 | Security headers on every Nginx response, plus CSP | Missing on `/` and `/assets/` (TD01) | Frame protection, nosniff and referrer policy everywhere. CSP `default-src 'self'` compatible with the bundle and Carbon fonts. | `docker/nginx/default.conf` | — | Move headers into a snippet included by each location. Add the CSP. Rebuild the web image. | `curl -I /`, `/assets/x.js` and `/api/health/live/` all show the headers | Compose smoke check with curl | low | **Done.** Header snippet in every location, CSP for the SPA, upstream duplicates hidden; verified with curl and a browser run under the CSP (VERIFICATION Phase II #4–6) |
| P0-2 | Commit or finish the in-progress learning-outcomes batch | Uncommitted, schema stale | Committed and checks green | learning_outcomes, curriculum, frontend | — | Regenerate the schema. Run `check.sh`. Commit with the owner's authorization. | `check.sh` passes | existing and new | low | **Ready, not committed.** Schema regenerated; `check.sh` green. Committing awaits the owner's authorization |
| P0-3 | Mobile navigation reachable | Overflows (TD06) | Every authorized module reachable at 320–390 px | `app/AppLayout.tsx` | P2-1 | Carbon UI shell with side nav and hamburger | Screenshot at 390 px shows the menu, and all links work | navigation test | medium | **Done.** Carbon UI Shell with overlay side navigation at ≤ 1056 px (Phase II #9) |

## P1 — Essential

| ID | Description | Current status | Expected outcome | Files / modules | Depends on | Steps | Acceptance criteria | Tests | Cx |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1-1 | Individual valuations, deliberation and committee judgment | INCORRECT (TD09) | `IndividualValuation` per evaluator; `QualityJudgment` (draft → in review → approved, locked) with justification, strengths, opportunities, linked evidence and indicators | evaluation_engine, quality_processes | — | Model and migration, services with `select_for_update`, approval permission, API, workspace UI | Several evaluators score the same criterion; the judgment is never averaged automatically; an approved judgment is immutable | service, constraint, API authorization and UI tests | high |
| P1-2 | Activities and schedule per process; meetings and minutes with commitments → activities | MISSING | Assignable tasks with deadlines, a "my tasks" list, and minutes linked to the committee | quality_processes, organization | P1-1 optional | Models, services, API, list and calendar views | Commitment converts to an activity; overdue detection | domain and API tests | high |
| P1-3 | Evidence request workflow and states (requested, received, outdated, correction requested) | PARTIAL (R10) | Request → upload → review cycle with reasons | evidence | — | State field, request model, services, UI | Rejection and correction require reasons; the requester sees pending items | domain and API tests | medium |
| P1-4 | Improvement measurement and effectiveness verification | PARTIAL (TD10) | Indicator, baseline, target, frequency; effectiveness result separate from execution | improvement_plans, indicators | — | Fields, services, UI | "Executed" does not imply "effective" | domain tests | medium |
| P1-5 | Work dashboard on Home with real, scoped counts | PARTIAL after Phase II: sample values removed; five scoped counts from existing endpoints. Still missing: "my pending items" (needs P1-2/P1-3) and a single `/dashboard/` endpoint | Active processes, my pending items, evidence awaiting review, overdue actions, each linking to filtered views | home, new selectors | P1-2, P1-3 | Selectors per module, one `/dashboard/` endpoint, KPI tiles | Counts match the database and respect scope | selector and API scope tests | medium |
| P1-6 | Surveys module (builder, bank, application, anonymity, results) | MISSING | Domain module per S§9 | new `surveys` app | P1-1 for links | Models, services, API, builder UI, results | Anonymous results never reveal identity; publishing is validated | full suite | high |
| P1-7 | CI and backup/restore | MISSING (TD13) | GitHub Actions; `scripts/backup.sh` and `scripts/restore.sh` with a restore test | `.github/`, `scripts/`, docs | — | Workflow and scripts | CI green; restore verified on a fresh stack | CI run, restore drill | medium |

## P2 — Important

| ID | Description | Current status | Expected outcome | Files / modules | Depends on | Steps | Acceptance criteria | Tests | Cx | Status after Phase II |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P2-1 | CurMan Design System on IBM Carbon (tokens, theme, shell, components, templates) | MISSING (TD05) | Phase II scope | `frontend/src/design-system/`, `app/`, `shared/` | — | See `docs/DESIGN-SYSTEM.md` | Section 29 criteria of the instruction | build, vitest, screenshots, axe | high | **Done (core).** Theme, tokens, shell, components, templates, docs; some feature panels still use token-themed native controls (see DESIGN-SYSTEM.md, Known limitations) |
| P2-2 | `ResourceList` on Carbon: sorting, confirmation, value formatting, field errors | PARTIAL (TD07, TD08) | Consistent list/form pattern | `shared/components/ResourceList.tsx` | P2-1 | Re-implement the rendering, keep the props | Existing tests pass; new behaviours tested | component tests | medium | **Done.** Carbon table, pagination, modal form, field-level errors, translated required checks, confirmations. Sorting not added |
| P2-3 | Fix instrument citation translation | INCORRECT (TD04) | Translated type labels | `regulatory_framework/models.py` | — | `get_document_type_display()` | Spanish UI shows "Acuerdo", "Decreto" | unit test | low | **Done.** `get_document_type_display()` + unit test |
| P2-4 | Development environment fixes | INCORRECT (TD02, TD03) | No connection leak; `/administration` reloads in dev | `settings/development.py`, `vite.config.ts` | — | One line each | Page tour without 500s; reload works | manual | low | **Done.** `CONN_MAX_AGE=0` in development; Vite proxy anchored (`^/admin/`) |
| P2-5 | Indicator links, imports, trends and charts | MISSING (R19–R21) | Linked, importable indicators with charts | indicators, frontend | P2-1 (charts) | Link model, import flow, chart component | Trend chart shows unit, period and source | tests | high | — |
| P2-6 | Typed schemas for remaining report actions | PARTIAL (TD12) | No `{"type": "object"}` responses | backend views | — | Response serializers | Generated types used without casts | schema check | low | — |
| P2-7 | Documentation consolidation | INCORRECT (TD11) | Consistent docs | `docs/` | — | Rewrite the limitations | No contradiction | review | low | **Done for the contradictions found:** ARCHITECTURE.md limitations and layout updated; DESIGN-SYSTEM.md, SECURITY.md (headers/CSP), DEVELOPMENT.md (checks, telemetry) updated |
| P2-8 | `check.sh`: system check, build, compose config | PARTIAL (TD16) | Stronger gate | `scripts/check.sh` | — | Add the steps | Gate fails on each | run | low | **Done.** System check, production build and compose validation added |

## P3 — Refinement

| ID | Description | Cx |
| --- | --- | --- |
| P3-1 | Gantt or calendar views for actions and activities (after P1-2) | medium |
| P3-2 | Master tables (*cuadros maestros*) | high |
| P3-3 | PDF/XLSX exports from structured data | medium |
| P3-4 | Notifications (deadlines, evidence and accreditation expiry) | medium |
| P3-5 | Historical comparison view across processes | medium |
| P3-6 | More indicator tests (TD14) | low |
| P3-7 | Remove the AI co-author trailer from history (owner decision; needs a force-push) | low |

## Implementation order

1. P0-2, then P0-1.
2. P2-4.
3. P2-1, together with P0-3 and P2-2.
4. P2-3, then P2-6.
5. P1-1.
6. P1-3, then P1-2.
7. P1-4.
8. P1-5.
9. P1-7.
10. P1-6.
11. P2-5.
12. P3 items.
