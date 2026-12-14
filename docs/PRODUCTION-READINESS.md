# Production readiness report

Date: 2026-12-12. Scope: the "Master product completion and production readiness" mandate.
Applies to the working tree on `main` (uncommitted at the time of writing), based on commit `80afe45`.

## Verdict

**Not yet production-ready.**

The software quality gates pass. Most mandated capabilities are implemented and tested. The gates
below that depend on people and institutions are still open: validation of the regulatory content,
real-user acceptance, and a production deployment rehearsal on the institution's infrastructure.
Code alone cannot close them.

## Verification evidence (all executed, all passing)

| Check | Result |
| --- | --- |
| `scripts/check.sh` (full gate: compilemessages, `check --fail-level WARNING`, makemigrations check, ruff, ruff format, mypy strict, pytest, OpenAPI freshness with `--fail-on-warn`, frontend typecheck/ESLint/Prettier/Vitest, production build, compose config) | exit 0 |
| Backend tests (PostgreSQL 18) | 333 passed |
| Frontend tests (Vitest) | 127 passed (20 files) |
| `manage.py check --deploy` under production settings | no errors; one deliberate warning (HSTS preload, see SECURITY.md), enforced by a test |
| `npm audit` (all and production dependencies) | 0 vulnerabilities |
| Accessibility: axe-core, WCAG 2.0/2.1/2.2 A and AA rules, headless Chromium, 10 new routes, populated and empty states | 0 violations |
| Backup and restore drill in an isolated Compose project | passed (see DEVELOPMENT.md) |
| Query-count regression tests on list endpoints (master tables, indicator observations) | constant number of queries as rows grow |

**Update 2026-12-13:** `pip-audit` (locked as a dev dependency) was run against every locked
package, runtime and dev: no known vulnerabilities. Four GitHub Actions workflows (`ci.yml`,
`quality.yml`, `security.yml`, `containers.yml`, see DEVELOPMENT.md) were pushed with `main`;
their first results on GitHub have not been reviewed yet.

**Update 2026-12-13 (later):** four improvements from the production-readiness plan were
implemented and pass the full gate (`scripts/check.sh`, 357 backend and 128 frontend tests):
regulatory source documents with checksums, a separate verification step, and stricter
publication blockers (verified copy, legal status, issue date) (§3.2: mechanism only, the content
is still pending validation); an absolute session lifetime (§21); `scripts/verify-backup.sh`,
called by `backup.sh`, plus a backup/verify/restore drill in `containers.yml` (§25.1–25.2;
the drill passed locally in an isolated Compose project, its first GitHub run has not been reviewed);
branch-coverage floors for critical modules (§24.1). Not addressed: the Trivy findings of the
`Containers` workflow (exact findings not yet available) and branch protection for `main`
(a repository setting; documenting it does not enforce it).

**Not run:**
- load and concurrency testing;
- manual screen-reader testing;
- sessions with real users.

## Requirements matrix (mandate sections)

Statuses:
- **Done**: implemented and verified by automated tests.
- **Partial**: implemented with a stated gap.
- **Open**: not implemented, or needs people or institutions.

| § | Requirement | Status | Evidence / gap |
| --- | --- | --- | --- |
| 3.1 | Distinct evaluation contexts (self-evaluation, CNA accreditation, MEN registration) | Done | `quality_processes` kinds and procedure domains; `test_kind_must_match_procedure_domain` |
| 3.2 | Data-driven regulatory framework with provenance | Partial | Mechanism done. Bundled content is **pending institutional and legal validation**. CNA guidelines of Dec 2025, MEN applicability rules, aspects and weights are not loaded (REGULATORY-FRAMEWORK.md) |
| 3.3 | Versioned evaluation models | Done | `evaluation_engine` tests |
| 3.4 | Historical freezing | Done | process snapshots, immutable published versions, resolution records, judgment immutability |
| 4.1–4.3 | Process configuration, lifecycle, concurrent processes | Done | `test_processes.py` |
| 5.1–5.3 | Individual assessments, deliberation and consensus, formal judgments | Done | `test_judgments.py` |
| 6.1–6.4 | Evidence lifecycle, requests, integrity, reuse | Done | `evidence` tests; requests now notify addressee and requester |
| 7.1 | Personal work dashboard | Done | `workspace`; `MyWorkPage` |
| 8–9 | Committees, meetings, minutes, decisions, commitments; activities | Done | `governance` tests; process activities |
| 10.1–10.3 | Improvement plans with three independent dimensions and effectiveness evaluation | Done | `test_effectiveness.py` |
| 11 | Surveys with integrity and privacy | Out of scope | The survey engine was removed (2026-12-14). Surveys run in outside tools; results will be entered in the module their subject belongs to |
| 12.1–12.4 | Indicators: definitions, data, trends, imports, relationships | Done | Threshold alerts on validated values notify the responsible person and the unit's indicator managers (`test_alerts.py`). Data from institutional systems comes in by file import, never by integration |
| 13 | Learning outcomes and curriculum | Done | `curriculum`, `learning_outcomes` tests |
| 14 | Master tables | Done | `master_tables`; ADR 0002; no official formats bundled (by design) |
| 15 | SIS/LMS integration | Out of scope | By design CurMan never integrates with institutional systems; users import the data (AGENTS.md) |
| 16.1–16.4 | Reports, typed schemas, exports (PDF/XLSX/CSV), historical comparison | Partial | Per-process reports and comparison done. Institution-wide report catalogue and official templates not implemented |
| 17 | Notifications | Done | in-app and e-mail, preferences, scheduled commands |
| 18.1–18.3 | Structure, users and roles, authorization | Done | `organization`, `access_control` tests; scope sweep in `tests_e2e` |
| 19.1–19.3 | Integrity, audit, reproducibility | Done | constraints, append-only audit with DB trigger |
| 19.4 | Retention and lifecycle (archival, retention periods) | Done (CurMan's own history) | Archived processes are read-only with everything under them; retention periods per kind of process, set by the institution with no defaults; archive package (ZIP + manifest with checksums) for the records-management system, which owns disposal. CurMan never deletes (`test_archive.py`). The periods themselves need institutional validation |
| 20.1–20.4 | Carbon design system, screens, interaction states, accessibility | Partial | Automated axe passes. Manual keyboard and screen-reader audit not performed |
| 20.5 | Usability validation with users | Open | Requires institutional users |
| 20.6 | Dark mode | Done (decision) | Deliberately not shipped; reasons and path in DESIGN-SYSTEM.md |
| 21.1–21.3 | Application security, personal data, verification | Partial | See Gate D |
| 22.1–22.4 | Performance, scalability, reliability, browser support | Partial | N+1 fixes with tests. No load tests. Main JS bundle 552 kB minified (169 kB gzip); lazy-loading the non-default locale is a known optimisation. Browser matrix not tested beyond Chromium (Playwright runs Chromium only) |
| 23 | Background jobs | Done | management commands and cron documentation |
| 24.1 | CI | Partial | Four workflows (gates, coverage, security scanning, container smoke test) pushed; first GitHub results not yet reviewed |
| 24.3 | Mandatory end-to-end scenarios | Partial | E2E-SCENARIOS.md: 9 verified, 6 partial, 1 not verified (real users); browser-driven Playwright journeys for scenarios 1–5, 7, 9 and 13 in CI |
| 25.1–25.2 | Backup and restoration | Done | scripts and drill |
| 25.3 | Monitoring and diagnostics | Partial | Liveness and readiness endpoints, request-id logs. No metrics or alerting, and logs are not structured |
| 25.4 | Deployment and upgrade procedures | Partial | DEVELOPMENT.md. The installed stack at `/opt/curman` was not rebuilt (not authorized) |
| 27 | Documentation | Partial | Technical, regulatory and operations docs updated. No end-user guide yet |

## Gates

| Gate | Result | Reason |
| --- | --- | --- |
| A Functional completeness | **Not passed (pending)** | Threshold alerts and archival with retention periods are implemented. Still open: the institution-wide report catalogue and official templates (§16) and usability validation (§20.5) |
| B Academic and regulatory correctness | **Not passed** | Mechanisms correct and tested. Regulatory content is pending institutional and legal validation, and recent CNA guidelines are not loaded |
| C Data integrity | Passed | DB constraints, `PROTECT`, append-only records with tests; improvement effectiveness separate from execution |
| D Security and privacy | **Not passed (pending)** | No open critical or high finding is known. Python dependency audit passed (2026-12-13). Still pending: independent security review, legal validation of data-protection notices; no MFA or antivirus by design |
| E UX, accessibility and usability | **Not passed** | Automated accessibility passes; manual assistive-technology testing and user validation not done |
| F Technical quality | Passed | full gate green; schema validated; migrations checked |
| G Performance and reliability | **Not passed (pending)** | No representative load or concurrency test yet |
| H Operational readiness | **Not passed (pending)** | Backup and restore drilled. CI pushed, first results not yet reviewed; no production deployment rehearsal; monitoring limited to health checks |
| I Institutional acceptance | **Not passed** | Scenario 16 (real users) not done; six scenarios partial |
| J Final scope closure | **Not passed** | Open items above |

## Next steps to production

1. Institutional and legal validation of the regulatory dataset.
   Load the validated CNA guidelines.
2. Review the first CI results on GitHub and fix any failure. Commission an independent security
   review.
3. Rehearse deployment on the target host: rebuild, migrate, backup, restore, and an upgrade from
   the previous version.
4. Load-test the main list and report endpoints with representative data volumes.
5. Manual accessibility audit (keyboard, NVDA/VoiceOver) and usability sessions with coordinators,
   evaluators and committee members (scenario 16).
6. Set the retention period for each kind of process from the institution's retention schedule,
   and agree with the records-management team how they receive archive packages.
