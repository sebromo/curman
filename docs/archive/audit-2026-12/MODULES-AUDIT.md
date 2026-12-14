# B. Module-by-module audit (state before Phase II)

Route counts come from Django's URL resolver (192 `/api/v1/` routes, including format variants).
Test counts come from `def test_` occurrences per app. All backend tests were executed and pass
(VERIFIED, see [VERIFICATION.md](VERIFICATION.md)). Status uses the classification of the audit
instruction.

## identity — IMPLEMENTED AND VERIFIED

- **Backend:**
  - Custom `User` with `preferred_language`.
  - Session, login, logout and language endpoints (`/api/v1/auth/*`, 8 routes).
  - 11 tests.
- **Frontend:** `features/identity/` — login, forgot/reset password and account pages, with
  tests (`passwords.test.tsx`).
- **Gap:** no profile avatar or user menu. Session actions are plain links in the header.

## access_control — IMPLEMENTED AND VERIFIED

- **Backend:**
  - `Role` and `RoleAssignment` (institution or org-subtree scope).
  - `ScopedViewSet` (`apps/access_control/drf.py`), enforcing module state, permission, unit
    scope and filter whitelists.
  - Account workflows and `/users/`, `/roles/`, `/assignments/`.
  - `seed_roles`.
  - 31 tests, including direct-API denial.
- **Frontend:** user and role administration inside `features/administration/AdministrationPage.tsx`.
- **Gap:** committee or process scopes are not modelled (`docs/ARCHITECTURE.md`, known
  limitations).

## audit — IMPLEMENTED AND VERIFIED (BACKEND), PARTIAL UI

- **Backend:**
  - Append-only `AuditRecord`, with ORM guards and a PostgreSQL trigger.
  - Read API `/api/v1/audit/`.
  - 13 tests.
- **Frontend:** listed in `AdministrationPage.tsx`. Filtering by entity/actor exists in the API
  filter whitelist only.

## module_registry — IMPLEMENTED AND VERIFIED

- **Backend:**
  - Definitions with dependency checks (`apps/module_registry/definitions.py`).
  - Enable/disable API.
  - Its tests live in `apps/audit/tests/test_audit_and_modules.py`.
- **Frontend:**
  - `ModulesPanel` (tested).
  - Navigation hides disabled modules (`app/AppLayout.tsx`).
  - `FeatureGuard` blocks their routes.

## organization — IMPLEMENTED AND VERIFIED

- **Backend:**
  - Unit types and hierarchy (materialized path), reorganizations, people, appointments,
    committees and memberships, user↔person links.
  - Institution profile with public branding.
  - Academic periods.
  - 26 routes, 27 tests.
- **Frontend:**
  - `OrganizationPage.tsx` (ResourceList sections) and `UnitTypesPanel.tsx` (tested).
  - `InstitutionPanel.tsx` (branding).
- **Gap:** committees have no meetings, minutes or commitments.

## regulatory_framework — IMPLEMENTED AND VERIFIED (BACKEND), PARTIAL UI

- **Backend:**
  - 12 models (instruments, sources, relations, frameworks, versions, node types, nodes,
    process types, rules, import batches, verification events, resolution records).
  - Applicability engine, editorial service and dataset importer.
  - 30 routes, 72 tests.
- **Frontend:**
  - `RegulatoryPage.tsx`, `components.tsx` and `ApplicabilityPanel.tsx`, with tests.
  - Lists, validation, structure tree and applicability query.
- **Defects:**
  - Instrument citations show untranslated type codes (`models.py:214`, VERIFIED in
    screenshots).
  - The page is very long and dense. A narrow column forces tables to wrap into 4–6 lines per
    row.
- **Data:** the bundled CNA/MEN baseline is pending validation. No aspects or weights. No MEN
  applicability rules.

## evidence — IMPLEMENTED AND VERIFIED (BACKEND), PARTIAL UI

- **Backend:**
  - Categories, items, immutable versions (hash, private storage, content inspection).
  - Links pinning a version to records, append-only reviews, separation of duties.
  - Usages listing and authorized download.
  - 14 routes, 21 tests.
- **Frontend:**
  - `EvidencePage.tsx` (lists, upload), `ReviewPanel.tsx`, `UsagesPanel.tsx`.
  - `EvidencePage.test.tsx`.
- **Gaps:**
  - No *requested*/*received*/*outdated* states and no evidence request workflow. The
    verification states are only `unverified`, `verified` and `rejected`
    (`apps/evidence/models.py:23`).
  - No "link to" picker UI per record type.

## evaluation_engine — PARTIALLY IMPLEMENTED (INCORRECT for committee deliberation)

- **Backend:**
  - Models and criteria versioning, scale levels, result bands, assignments, progress,
    immutable results.
  - 24 routes, 25 tests.
  - `docs/EVALUATION-METHODOLOGY.md`.
- **Frontend:**
  - `EvaluationPage.tsx`, `ModelDetail.tsx`, `EvaluationDetail.tsx` (scoring grid), with test.
- **Incorrect:** `EvaluationScore` is unique per `(evaluation, criterion)`
  (`apps/evaluation_engine/models.py:249`). Individual valuations by several evaluators, the
  deliberation and the committee's judgment cannot be stored separately. The specification
  requires keeping them distinct and never averaging automatically.

## curriculum — IMPLEMENTED AND VERIFIED (BACKEND), PARTIAL UI

- **Backend:**
  - Programs, versions (immutable when published), courses with prerequisites, new draft,
    comparison, reviews.
  - 12 routes, 9 tests.
- **Frontend (committed):** programs and versions only.
- **Uncommitted work:** adds courses, reviews, new draft and comparison
  (`CurriculumPage.tsx`).
- **Defect:** three API messages were not translatable (fixed in the uncommitted work).

## learning_outcomes — BACKEND ONLY (committed); UI in uncommitted work

- **Backend:**
  - Levels, outcomes, mappings, alignments to framework nodes, assessments with counts.
  - Coverage, achievement and traceability selectors, and copy between versions.
  - 15 routes, 9 tests.
- **Frontend:** no committed screen. The uncommitted `features/learning-outcomes/` adds the full
  UI and a test.
- **Gap:** the chain stops at evidence. There is no link from an outcome result to an
  improvement action.

## improvement_plans — PARTIALLY IMPLEMENTED

- **Backend:**
  - Plans, actions, progress history, verification that requires evidence, summary and overdue
    selectors.
  - 13 routes, 10 tests.
- **Frontend:** `ImprovementPage.tsx` (lists and summary).
- **Gaps:**
  - No indicator, baseline, target or effectiveness on actions; `verified` covers both execution
    and effectiveness.
  - No Gantt or calendar view.
  - `origin_reference` is text. Real traceability exists only from `quality_processes.Finding`.

## quality_processes — IMPLEMENTED AND VERIFIED (BACKEND), PARTIAL UI

- **Backend:**
  - Kinds: self-evaluation, CNA and MEN.
  - 12-state lifecycle with guarded transitions and `StatusChange` history.
  - Framework pin, requirements, participants, findings, readiness, dossier, external decisions,
    relations to previous processes, plan creation from findings.
  - 20 routes, 19 tests.
- **Frontend:**
  - `QualityPage.tsx` (tabs per kind), `ProcessCreateWizard.tsx` (multi-step),
    `ProcessDetail.tsx` (816 lines, the largest screen).
- **Gaps:**
  - No activity or schedule model.
  - Readiness counts requirements and evidence only, not judgments or plans.
  - A finding links to one requirement.

## indicators — IMPLEMENTED BUT PARTIALLY VERIFIED

- **Backend:**
  - Definitions (versioned, publication, retirement), observations with append-only revisions.
  - 10 routes, 5 tests (the lowest coverage of any module).
- **Frontend:** `IndicatorsPage.tsx`, `IndicatorEditor.tsx`, `ObservationHistory.tsx`, with test.
- **Gaps:**
  - No formula editor beyond numerator/denominator, no import, no trends or charts.
  - No links to framework nodes, findings or actions.

## home — VISUAL ONLY

`features/home/HomePage.tsx` shows a welcome text, the readiness of the service and a
locale-formatting sample with fixed values (lines 12–17). It is not a work dashboard. No pending
tasks, processes or alerts.

## Missing modules (MISSING, VERIFIED by search)

| Capability | Evidence of absence |
| --- | --- |
| Surveys and participation instruments | No app, model or route matching survey/instrument responses |
| Dashboards by role | Only `HomePage.tsx` and the improvement summary |
| Reports and exports (PDF/XLSX) | No export routes, no document libraries in `pyproject.toml` |
| Notifications | None in the backend or frontend |
| Meetings, minutes, activities, schedule | None |
| Master tables (*cuadros maestros*) | None |
| Data imports (indicators, SIS) | Only the regulatory dataset importer |
| CI (GitHub Actions) | `.github/workflows/` does not exist |
| Backup/restore scripts | `scripts/` has only `check.sh`, `generate-api-types.sh`, `setup-env.sh` |
