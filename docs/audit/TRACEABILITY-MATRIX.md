# C. Requirements traceability matrix (state before Phase II)

## Sources

| Code | Source |
| --- | --- |
| **A** | `AGENTS.md` |
| **M§n** | "MASTER DEVELOPMENT MANDATE", section n. Recovered from the earlier agent session's transcript stored on this machine. |
| **S§n** | The Spanish "Rediseño funcional" specification prompt. The `dev1` agent received it. |
| **C§n** | The audit and Carbon instruction (this assignment). |

Copilot conversations that produced earlier commits are not available. Their intent is inferred
only from commit messages and documentation.

## Columns

- **Severity:** C critical, H high, M medium, L low.
- **Evidence:** VERIFIED unless stated otherwise.

## Matrix

| ID | Requirement | Module | Expected behavior | Actual implementation | Evidence | Status | Sev. | Dependencies |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R01 | Modular monolith, Django/DRF/PostgreSQL, React/TS/Vite | all (A, M§2) | One backend, one DB, feature folders | As required | `backend/apps/*`, `frontend/src/features/*` | IMPLEMENTED AND VERIFIED | — | — |
| R02 | Spanish default, full English, no hardcoded UI text | i18n (A) | Keys in both languages, parity test | ESLint i18n rule and parity test pass. Instrument citations leak English codes. | `shared/i18n/locales.test.ts`; `regulatory_framework/models.py:214` | INCORRECT (partial) | M | R08 |
| R03 | Backend-enforced authorization and scope | access_control (A, M§4) | Every API checks permission, module, unit | `ScopedViewSet`; 31 tests incl. direct API denial | `apps/access_control/drf.py` | IMPLEMENTED AND VERIFIED | — | — |
| R04 | Append-only audit, consultable | audit (M§18) | Immutable records, filterable UI | ORM guard, DB trigger, API, admin list | `apps/audit/`, `AdministrationPage.tsx` | IMPLEMENTED AND VERIFIED | — | — |
| R05 | Data-driven, versioned regulatory framework with provenance | regulatory (A, M§6) | Immutable published versions, verification levels | Implemented. Baseline pending validation. | `apps/regulatory_framework/`, 72 tests | IMPLEMENTED AND VERIFIED | — | Institutional validation (BLOCKED for content) |
| R06 | Process as the central entity; distinct CNA/MEN/self-evaluation | quality_processes (S§4, M§13) | Kinds, framework pin, lifecycle, history | 12-state lifecycle, pin, requirements, decisions | `apps/quality_processes/` | IMPLEMENTED AND VERIFIED | — | R05 |
| R07 | Process creation wizard (4 steps) | quality UI (S§6.2) | Identification, framework, period, confirmation | `ProcessCreateWizard.tsx` | `QualityPage.test.tsx` | IMPLEMENTED AND VERIFIED | — | R06 |
| R08 | Regulatory screens usable | regulatory UI (M§6.7) | Readable lists, validation, structure | Functional, but dense and wrapped, with English codes | screenshot `desktop-regulatory.png` | PARTIALLY IMPLEMENTED | M | R40 |
| R09 | Evidence: immutable versions, private storage, content checks | evidence (A, M§8) | Upload validation, authorized download | Implemented | `apps/evidence/content_checks.py`, 21 tests | IMPLEMENTED AND VERIFIED | — | — |
| R10 | Evidence states requested → received → review → approved/rejected → outdated | evidence (S§10.4) | Request workflow, correction requests | Only unverified/verified/rejected. No request workflow. | `apps/evidence/models.py:23` | PARTIALLY IMPLEMENTED | H | — |
| R11 | Evidence linked to many element types without duplicate files | evidence (S§10.3) | Generic links | `EvidenceLink` with configured target types | `EVIDENCE_LINK_TARGETS` in `config/settings/base.py` | IMPLEMENTED AND VERIFIED | — | — |
| R12 | Individual valuations separate from committee judgment; deliberation | evaluation (S§11.2 E–G) | Per-evaluator records, deliberation, approved judgment | One score per criterion per evaluation | `evaluation_engine/models.py:249` | INCORRECT | H | R13 |
| R13 | Quality judgment with approval workflow | evaluation / quality (S§11.2 G) | Draft → review → approved, locked | Narrative on score. No judgment entity. | `EvaluationScore.narrative` | MISSING | H | R12 |
| R14 | Findings typed and linked to several elements | quality (S§12) | Strength, weakness, risk...; many links | Kinds strength/weakness/recommendation/observation; one requirement FK | `quality_processes/models.py:346-375` | PARTIALLY IMPLEMENTED | M | — |
| R15 | Improvement plan from findings, traceable | improvement / quality (M§12) | Finding → plan → action → verified outcome | Implemented via `create_improvement_plan` | `quality_processes/services.py:564` | IMPLEMENTED AND VERIFIED | — | R14 |
| R16 | Action measurement: indicator, baseline, target, effectiveness | improvement (S§13.3–13.5) | Effectiveness separate from execution | Progress %, verification with evidence. No baseline/target/effectiveness. | `improvement_plans/models.py:77-106` | PARTIALLY IMPLEMENTED | H | R18 |
| R17 | Improvement schedule (table and Gantt) | improvement (S§13.6) | Timeline view | None | — | MISSING | L | — |
| R18 | Indicator catalogue, versioned definitions, values with history | indicators (S§8) | Definitions, values, validation | Implemented (numerator/denominator) | `apps/indicators/` | IMPLEMENTED BUT UNVERIFIED in UI workflows (5 backend tests) | M | — |
| R19 | Indicators linked to framework elements, findings, actions | indicators (S§8.3) | Many-to-many links | None | `apps/indicators/models.py` (no such FK) | MISSING | M | R18 |
| R20 | Indicator import with preview/validation | indicators (S§8.5, S§16) | CSV/XLSX flow | None | — | MISSING | M | R18 |
| R21 | Indicator trends and charts | indicators (S§8.6) | Line/bar charts with source | None | — | MISSING | M | R31 |
| R22 | Surveys: builder, question bank, application, anonymity, results | surveys (S§9) | Full module | None | — | MISSING | H | R03 |
| R23 | Curriculum versions, courses, comparison, reviews | curriculum (M§10) | Full workflow | Backend complete. UI for programs/versions only (courses/reviews in uncommitted work). | `CurriculumPage.tsx` | PARTIALLY IMPLEMENTED | M | — |
| R24 | Learning-outcome coverage/achievement/traceability reports | learning_outcomes (M§11) | Usable reports | Backend complete. UI only in uncommitted work. | `apps/learning_outcomes/selectors.py` | BACKEND ONLY | M | R23 |
| R25 | Committees, members, meetings, minutes, commitments | organization (S§15) | Meetings and minutes with commitments → activities | Committees and memberships only | `organization.Committee` | PARTIALLY IMPLEMENTED | M | R26 |
| R26 | Activities and schedule per process | quality (S§15.2) | Activities, responsible, deadlines | None | — | MISSING | H | R06 |
| R27 | Master tables (*cuadros maestros*) | new (S§14) | Configurable matrices | None | — | MISSING | L | R18 |
| R28 | Home as a work dashboard | home (S§6.1, M§15) | Real counts, tasks, alerts | Sample formatting values | `HomePage.tsx:12-17` | VISUAL ONLY | H | R26, R10 |
| R29 | Role dashboards with traceable charts | dashboards (S§17, M§15) | Data-backed widgets with drill-down | Improvement summary only | `ImprovementPage.tsx` | MISSING | M | R28 |
| R30 | Process integrity validation before closing | quality (S§18) | Rule list with "go to element" | `readiness` (requirements and evidence) and transition blockers | `quality_processes/selectors.py:27` | PARTIALLY IMPLEMENTED | M | R13 |
| R31 | Reports and exports (PDF/XLSX) from real data | reports (M§14) | Generated documents | None | — | MISSING | M | — |
| R32 | Notifications | notifications (M§26) | In-app alerts for deadlines and expiry | None | — | MISSING | M | — |
| R33 | Historical comparison across processes | quality (S§19) | Compare processes, indicators, findings | Process relations exist. No comparison view. | `QualityProcessRelation` | PARTIALLY IMPLEMENTED | L | R06 |
| R34 | CI with least-privilege permissions | ops (M§22) | Workflows on PR and main | None | no `.github/workflows` | MISSING | H | — |
| R35 | Backup and tested restore | ops (M§23) | Scripts and documented restore test | None | `scripts/` | MISSING | H | — |
| R36 | Security headers and CSP | security (M§24) | Frame protection, CSP on all responses | Missing on SPA responses. No CSP. | `docker/nginx/default.conf`; `curl -I /` | INCORRECT | C | — |
| R37 | Health checks verify dependencies | ops (M§28) | DB-aware readiness | `/api/health/ready/` checks the DB | `common/views.py` | IMPLEMENTED AND VERIFIED | — | — |
| R38 | Documentation consistent with code | docs (A, M§25) | No contradictions | `ARCHITECTURE.md` "Known limitations" contradicts `MODULES.md` | `docs/ARCHITECTURE.md:95-110` | INCORRECT | M | — |
| R39 | Responsive, accessible UI | frontend (A, M§16, C§25–26) | Works on phones; WCAG 2.2 AA | Skip link and labels exist. Nav overflows at 390 px. | `mobile-*.png` screenshots | INCORRECT | H | R40 |
| R40 | Carbon-based CurMan Design System | frontend (C§16–27) | Tokens, shell, components, templates | Not present: no Carbon dependency, 9 CSS variables | `package.json`, `styles/app.css` | MISSING | H | — |
| R41 | Organization-agnostic product | all (A, `dev1`) | No institution-specific values | Satisfied. Branding comes from `InstitutionProfile`. | `AGENTS.md`, `organization/models.py` | IMPLEMENTED AND VERIFIED | — | — |
| R42 | Phase-one specification document (S§23 deliverables 1–9) | docs (S) | Written specification before coding | Not produced. The `dev1` agent implemented code instead. | no spec file in `docs/` | MISSING | M | — |
