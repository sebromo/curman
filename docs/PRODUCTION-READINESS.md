# Production readiness report

Date: 2026-12-12, criteria revised 2026-12-14. Scope: the "Master product completion and
production readiness" mandate. The go-live criteria below apply to `main` after PR #15; the
requirements matrix keeps its history.

## Verdict

**The software is ready for a pilot; the institution is not yet ready to run it.**

The software criteria (S1–S7 below) are met and verified automatically. What stands between
CurMan and production now are decisions and work that only the institution can do: who operates
it, how backups and recovery are set, legal approval of the personal-data notices, and a
deployment on its own servers. Real-user acceptance and validated regulatory content are
criteria for full rollout; the pilot is how they get done.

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
| 22.1–22.4 | Performance, scalability, reliability, browser support | Partial | N+1 fixes with tests. Load and concurrency test on synthetic data (see Load test); not yet on the target host. Main JS bundle 552 kB minified (169 kB gzip); lazy-loading the non-default locale is a known optimisation. Browser matrix not tested beyond Chromium (Playwright runs Chromium only) |
| 23 | Background jobs | Done | management commands and cron documentation |
| 24.1 | CI | Done | Five workflows (gates and browser tests, coverage, security scanning, containers with backup drill and upgrade rehearsal, translations) green on PR #15 |
| 24.3 | Mandatory end-to-end scenarios | Partial | E2E-SCENARIOS.md: 9 verified, 6 partial, 1 not verified (real users); browser-driven Playwright journeys for scenarios 1–5, 7, 9 and 13 in CI |
| 25.1–25.2 | Backup and restoration | Done | scripts and drill |
| 25.3 | Monitoring and diagnostics | Done (hooks) | Liveness and readiness endpoints, `ops_check` with exit codes for alerting, error e-mails (`CURMAN_ADMINS`), JSON logs with request ids. Wiring them to the institution's alerting is criterion P3; no metrics dashboards |
| 25.4 | Deployment and upgrade procedures | Partial | DEVELOPMENT.md; upgrade rehearsal from the previous release in `containers.yml`. Deployment on the institution's host is criterion P3 |
| 27 | Documentation | Partial | Technical, regulatory and operations docs updated. No end-user guide yet |

## Go-live criteria

Production readiness is judged in two stages. A **pilot** runs CurMan with real data for a
limited group (for example one faculty or two programs) on the institution's servers. **Full
rollout** opens it to every unit. A criterion is a blocker only for the stage it names; the
owner is who can close it.

These criteria replace the earlier gates A–J (2026-12-12). Those mixed software checks with
institutional decisions, counted things CurMan deliberately does not do as missing (official
report templates are institutional content, not a product feature), reported transient status
("CI still running") as a criterion, and ended with a gate (J) that only restated the others.
They also left out what most often stops a go-live: a named operator, agreed recovery objectives,
and the initial data load.

### Software (the product's own obligations)

| # | Criterion | Status | Evidence |
| --- | --- | --- | --- |
| S1 | Functional scope agreed for the release is implemented and tested | Met | Requirements matrix above; 604 backend, 177 frontend and 32 browser tests |
| S2 | Data integrity and history: constraints, append-only records, read-only archive | Met | `PROTECT`, append-only models and DB trigger; `test_archive.py` |
| S3 | Authorization and scope enforced in the backend | Met | Scope tests in every module; `e2e/access.spec.ts` |
| S4 | Security hygiene: dependency audits, static analysis, secret scan, image scan, deploy checks | Met | `security.yml`, `containers.yml` green on PR #15 |
| S5 | Performance at the expected size, and safe concurrent writes | Met (synthetic data) | Load test below. Repeat on the target host with the institution's numbers |
| S6 | Deployable and upgradable: build, migrate, backup, restore, upgrade in place | Met (CI) | `containers.yml` smoke, backup/restore drill and upgrade rehearsal |
| S7 | Observable: health endpoints, operations check, error e-mails, structured logs | Met | `ops_check`, `CURMAN_ADMINS`, `CURMAN_LOG_FORMAT=json` (DEVELOPMENT.md "Monitoring") |

### Before the pilot (blockers; owner: the institution)

| # | Criterion | Status |
| --- | --- | --- |
| P1 | A named operator (team and person) who deploys, patches, restores and answers incidents, with a short runbook | Open |
| P2 | Recovery point and recovery time objectives agreed; scheduled backups copied off the host; one restore drilled on the target host | Open |
| P3 | Deployed on the target host with HTTPS, its host name and, if used, institutional sign-in; `ops_check` and backup age wired to the institution's alerting | Open |
| P4 | Personal-data notices and processing approved by the institution's legal or data-protection office (in Colombia, Ley 1581 of 2012 applies; CurMan does not decide what it requires) | Open |
| P5 | Initial data loaded for the pilot scope: structure, people, roles; the evaluation framework the pilot uses | Open |
| P6 | Regulatory content the pilot relies on is at least institutionally validated, or the pilot uses it explicitly as "pending validation" for practice | Open |

### Before full rollout (blockers)

| # | Criterion | Owner | Status |
| --- | --- | --- | --- |
| R1 | Pilot users completed the core workflows and their findings are fixed or accepted (scenario 16) | Institution, product | Open |
| R2 | Independent security review, or penetration test if CurMan is reachable from the internet | Institution | Open |
| R3 | Load test repeated on the target host with the institution's expected users and data volume, against agreed response-time targets | Institution, operator | Open |
| R4 | CNA/MEN content used in official processes is legally validated and published | Institution | Open |
| R5 | Retention periods set for each kind of process, and the records-management team agrees how they receive archive packages | Institution | Open |
| R6 | Accessibility: manual keyboard and screen-reader check of the core workflows, at the level the institution is bound to | Institution, product | Open |

### Not blockers

- Official CNA/MEN report templates: reports are built from dataset views and issued as frozen
  copies. An institution that needs a fixed official layout supplies it as content.
- Dark mode, MFA inside CurMan (use institutional sign-in), antivirus scanning of uploads (do it at
  the institution's file gateway if required), metrics dashboards.

## Load test (2026-12-14)

Synthetic data at scale 1 (`tests_load/seed.py`: 92 accounts, 120 processes, 8 640 requirements,
3 600 evidence items, 960 indicator results, 4 600 notifications, 50 000 audit records), production
settings, gunicorn with 3 workers, PostgreSQL 16, all on one 4-core development container (the load
generator shared the same CPUs), mean pause of 1 s between a user's requests unless stated.

| Run | Requests | Throughput | p50 | p95 | p99 | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| 40 users, 90 s | 3 843 | 42 req/s | 26 ms | 51 ms | 92 ms | 0 |
| 150 users, 0.5 s pause, 90 s | 11 157 | 122 req/s | 762 ms | 888 ms | 967 ms | 0 |
| 20 sessions submit the same new indicator result at once | 20 | — | — | — | — | 1 created, 19 refused, no 5xx |

At 40 concurrent users every screen answered in under 100 ms at p95. At 150 users with half the
pause the three workers were saturated (about 120 req/s): latency rose evenly on every endpoint,
which is queueing, not a slow query, and nothing failed. More workers or CPUs raise that ceiling.
These numbers describe this container, not the institution's servers (criterion R3).

## Next steps to production

1. Institution: name the operator and agree RPO/RTO (P1, P2).
2. Institution and operator: deploy on the target host with HTTPS, schedule backups with an
   off-host copy, drill a restore, and wire `ops_check` and the backup-age check to alerting (P2, P3).
3. Legal or data-protection office: approve the personal-data notices (P4).
4. Load the pilot's structure, people, roles and framework; decide how the pilot treats
   regulatory content that is still pending validation (P5, P6).
5. Run the pilot; then close R1–R6 before full rollout.
