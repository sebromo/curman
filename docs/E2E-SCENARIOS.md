# Mandatory end-to-end scenarios — verification status

How each mandatory scenario is verified today. "Automated" means it runs in `scripts/check.sh`
(and CI) against PostgreSQL. Most scenarios are covered by **API and service-level tests per
module**; `backend/tests_e2e/` holds cross-module journeys through the HTTP API with real session
login and CSRF enforcement. There is **no browser-driven UI automation** (no Playwright/Cypress):
the frontend is covered by Vitest component tests with a mocked API.

Status: **Verified** = the whole scenario is exercised by automated tests; **Partial** = the core
rules are tested but not as one continuous journey, or a step is missing; **Not verified**.

| # | Scenario | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Administrator configures institution, structure, users, roles, permissions | Partial | `organization/tests/test_institution.py`, `test_unit_types.py`, `test_organization_and_access.py`; `access_control/tests/test_accounts.py`, `test_assignment_security.py`. Each step tested; no single journey test. |
| 2 | Coordinator creates a self-evaluation process, pins framework and model, configures dates and participants, activates it | Verified | `quality_processes/tests/test_processes.py` (`test_pin_uses_engine_and_records_resolution`, `test_full_external_lifecycle`, `test_api_flow_and_readiness`, observation-window tests); `test_judgments.py::test_activation_takes_a_snapshot` |
| 3 | Evaluator receives an assignment, records and submits a justified individual assessment | Verified | `test_judgments.py` (`test_assessment_needs_argument_and_valid_level`, `test_submission_is_versioned_and_locked`, `test_only_assigned_assessors_once_assignments_exist`, `test_api_assessors_do_not_see_each_other`) |
| 4 | Committee deliberates, records dissent and consensus, issues a justified formal judgment | Verified | `test_judgments.py` (`test_deliberation_records_dissent_and_membership`, `test_summary_informs_but_never_creates_a_judgment`, `test_judgment_lifecycle_immutability_and_correction`, `test_review_is_blocked_until_required_judgments_are_approved`) |
| 5 | Evidence request → upload → correction → new version → approval, history preserved | Verified | `tests_e2e/test_scenarios.py::test_scenario_5_evidence_request_with_correction` (HTTP, session + CSRF, notifications, my-work); `evidence/tests/test_requests.py` |
| 6 | Meeting, minutes, decisions, commitments with responsible persons and deadlines, tracked to completion | Verified | `governance/tests/test_governance_and_work.py` (`test_meeting_minutes_decisions_commitments_and_follow_up`, `test_api_commitment_visible_to_responsible_only`, reminders) |
| 7 | Improvement plan from a finding; execution, deliverables, measurement, formal effectiveness evaluation | Verified | `test_processes.py::test_improvement_plan_from_findings`; `improvement_plans/tests/test_effectiveness.py` (all six tests); `test_improvement_plans.py` |
| 8 | Survey designed, published, distributed, answered, analysed, findings associated with the process | Partial | `surveys/tests/test_surveys.py` covers design, immutability, single-use links, anonymity, small-group suppression, comparison, export. Surveys can link to a process, but turning survey results into process findings is a manual step and has no test. |
| 9 | Indicator configured, populated (entry or import), calculated, analysed over time, linked to criteria and improvement actions | Partial | `indicators/tests/test_indicators.py`, `test_analytics.py` (calculation, revisions, validation, import, trend). Links to framework nodes and to improvement objectives exist in the data model but have no dedicated test. |
| 10 | Learning outcomes mapped to curriculum versions and courses, assessed, reported with coverage and achievement | Verified | `curriculum/tests/test_curriculum_and_outcomes.py`; `learning_outcomes/tests/test_traceability.py` |
| 11 | Complete self-evaluation report generated and exported; output reflects model, process, evidence, history | Partial | `quality_processes/tests/test_reports.py::test_report_includes_approved_judgments_in_every_format` (PDF/XLSX/CSV content). The report lists requirements, judgments, findings and improvement dimensions; it is CurMan's own layout, not an official CNA/MEN template. |
| 12 | Two processes from different periods compared without treating incompatible models as equivalent | Verified | `test_reports.py::test_comparison_flags_framework_changes`; `surveys::test_comparison_flags_incomparable_questions`; `indicators::test_trend_marks_definition_changes` |
| 13 | Users from other scopes are denied restricted data | Verified | `tests_e2e/test_scenarios.py::test_scenario_13_other_scope_sees_nothing`; per-module scope tests (`*_scope*`, `*outside_scope*`, `*out_of_scope*`) in every functional module |
| 14 | Completed historical process stays consistent after the model and configuration change | Partial | Immutability is tested piecewise: `evaluation_engine::test_results_are_snapshots_and_reproducible`, `test_published_models_are_immutable`; `regulatory_framework::test_record_survives_later_rule_changes`; judgment immutability; process snapshots. No single journey test that changes the model after a closed process. |
| 15 | Backup created and restored in an isolated environment; database and private files verified | Verified (manual drill) | `scripts/backup.sh` / `scripts/restore.sh` drilled on 2026-12-12 against an isolated `curman-drill` Compose project; see `docs/DEVELOPMENT.md` "Backup and restore". Not part of CI. |
| 16 | Representative institutional users complete core workflows in the real UI | **Not verified** | Requires sessions with real academic users; cannot be carried out by the development team alone. |

Also automated in `tests_e2e`: `test_writes_without_csrf_token_are_refused`.
