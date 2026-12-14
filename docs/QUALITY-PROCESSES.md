# Quality processes (`quality_processes`)

One module tracks the institution's **self-evaluation**, **high-quality accreditation (CNA)** and
**qualified registration (MEN)** processes, for a program or for the institution. Which framework
version and which requirements apply are regulatory *data* (see
[REGULATORY-FRAMEWORK.md](REGULATORY-FRAMEWORK.md)); this module records how one process works
through them.

## What CurMan does and does not do

- It prepares and documents the process: plan, requirements, evidence, evaluation, findings,
  approval, dossier, decision, follow-up.
- It **does not file anything** with the CNA, the MEN or SACES/CNA platforms. Filing happens in
  those systems; CurMan records the filing date and number (`submitted`) and later the authority's
  decision. No screen or API claims an external submission happened.

## Process workspace

The quality-process page separates processes by kind. Creating a process uses a three-step form:

1. **Process and subject:** name, program or institutional unit, external procedure where
   applicable, and optional primary academic period. For program processes the responsible unit is
   taken from the program.
2. **Period and observation window:** description, reference/filing date, planned process dates,
   and the start/end dates of the information observation period.
3. **Historical continuity:** optionally link closed or archived processes for the same kind and
   program or unit. The selected relationship is recorded as continuity, renewal, or reference.

The detail view shows the selected subject, period, version, status and date windows. While the
process is not locked, a user with `change_qualityprocess` may update planned and observation dates.
The backend and database reject reversed date ranges. Historical links can also be added from the
detail view; a link does not edit the earlier process and cannot point to an active process, a
different subject, or the process itself. Unique and self-link constraints are enforced in the
database, and both sides of a relationship are protected from deletion.

Improvement-plan creation uses checkboxes populated from the current process's unplanned weaknesses
and recommendations; users do not need to look up or enter database IDs. Each selected finding
still becomes an action through the improvement-plans service.

The history endpoints are `GET /api/v1/quality/processes/{id}/previous-processes/` and
`POST /api/v1/quality/processes/{id}/link-previous-processes/`. Creation can include
`previous_processes` and `previous_process_relation` in the same transaction. Read access is scoped
to the process unit; linking requires `change_qualityprocess`.

## Lifecycle

`draft → planning → active → evidence_collection → evaluation → consolidation → review → approved`
then `submitted → closed` (accreditation/registration) or `closed` (self-evaluation), then
`archived`. Any status before approval can go one step back (with a reason) or be `cancelled`
(with a reason). Every change is appended to `StatusChange` and audited.

Guards (the API explains unmet ones in `readiness.transitions[].blockers`):

| Move | Requires |
|---|---|
| planning → active | pinned framework version (external kinds); at least one coordinator |
| active → evidence_collection | requirements mapped from the pinned version |
| evidence_collection → evaluation | — (if an evaluation model is set, an evaluation is started) |
| evaluation → consolidation | the evaluation, if any, is closed |
| consolidation → review | every requirement `ready` or `not_applicable` (with reason); at least one finding |
| review → approved | permission `approve_qualityprocess`; the pin is not provisional |
| approved → submitted | filing date (and optional filing number) |
| submitted → closed | the authority's decision is recorded |

From `approved` on, requirements, participants and findings are frozen (model guards). External
recommendations and the links from findings to improvement plans can still be added.

## Framework version

`pin-version` uses the applicability engine for the process type, subject and reference (filing)
date, and stores the answer as a `ResolutionRecord`. Choosing another version — or any version when
the engine has no answer — needs a written reason. The pin is **provisional** when the version is
not published or the engine's answer relied on unvalidated content; a provisional pin blocks
approval. The pin can change only in draft/planning and before requirements are mapped. Later
regulatory changes never alter a pinned process.

## Requirements, evidence and readiness

`map-requirements` copies every element of the pinned version (factors, characteristics,
conditions) into `Requirement` rows with their hierarchy, code and name (idempotent). Evidence is
attached to a requirement with the evidence module's link endpoint (target
`quality_processes.requirement`), which pins an exact evidence version. `readiness` reports
requirement counts by status, percentage ready, requirements without evidence or with unverified
evidence, finding counts and the blockers of each possible move. `dossier` returns the full
package as data (process, requirements with their evidence, findings, participants) for exports.

## Findings and follow-up

Findings are strengths, weaknesses, observations (from the self-evaluation or peer visit) and
external recommendations (entered with the decision). `improvement-plan` turns chosen weaknesses
and recommendations into an improvement plan (origin = the process kind) with one action each,
through the improvement-plans services; each finding keeps a link to its plan and action.

## Snapshot, assessment, deliberation and judgment

- **Snapshot.** Activation, approval and authorized corrections store an immutable
  `ProcessSnapshot` of the process configuration (pinned framework version and pin reason, period
  and observation window, objectives, participants, requirement count), with actor and reason.
  The requirements themselves stay mapped to the pinned version, which never changes once published.
- **Individual assessments.** Coordinators assign assessors to the whole process or to single
  requirements. Each assessor records an assessment (value or qualitative level, argument,
  strengths, weaknesses, evidence gaps, proposals), saved as numbered revisions. Submitted
  assessments are read-only unless a reviewer requests a revision (with a reason). Assessors see
  only their own; `review_individualassessment` sees all in scope.
- **Deliberation.** A committee deliberates per requirement; entries (observation, objection,
  evidence request, proposal, dissent) are append-only. Closing records the kind of agreement
  (unanimous, consensus, majority, no agreement) and a conclusion; majority or dissent requires
  the dissenting positions in writing (`close_deliberation`).
- **Academic judgment.** A formal judgment per requirement needs a closed deliberation and a
  justification; draft → in review → approved (`approve_academicjudgment`). Approved judgments are
  immutable; a correction creates a new version with a reason and marks the old one superseded.
  Assessments never become judgments automatically. Moving the process to review is blocked until
  every applicable requirement has an approved judgment.

## Activities

Process activities (task, milestone, deliverable) with responsible person, collaborators, dates,
progress, dependencies and comments. Blocking requires a reason (database constraint); completing
a deliverable needs an evidence version and passes through review; only coordinators cancel. The personal "My work" dashboard (`workspace`) lists them.

## Reports and historical comparison

`/api/v1/quality-processes/processes/{id}/report/?as=pdf|xlsx|csv` renders the dossier (process,
requirements with approved judgments, findings, improvement dimensions, readiness).
`/compare/?other={id}` matches requirements of two processes by code and reports previous and
current values; it warns when the framework version, evaluation scale or evaluation model differ,
and does not compute differences across different scales. Reports are generated from recorded
data and are not proof of filing with any authority.

## Permissions (scoped to the process's responsible unit)

`view/add/change_qualityprocess`, `transition_qualityprocess`, `approve_qualityprocess`,
`add/change_participant`, `change_requirement`, `add/change_finding`, `add_externaldecision`,
`review_individualassessment`, `close_deliberation`, `approve_academicjudgment`.
Participation in a process never grants permissions.

## Not implemented

Peer-visit scheduling, official CNA/MEN report templates (the per-process PDF/XLSX/CSV reports are
CurMan's own layout),
automatic reminders before accreditation/registration expiry (the decision stores `valid_until`;
notifications can use it).

## Archive and retention

`closed → archived` is the formal end of a process. From then on the process and every record
under it (participants, requirements, findings, decision, snapshots, assessments, deliberations,
judgments, activities and comments) refuse changes in the models, whatever API or service writes
them; evidence cannot be linked to them, and no new committee meeting or table snapshot can point
at the process. There is no transition out of `archived`.

- **Archived list**: the Quality screen has an *Archived* switch (`?status=archived`) with the
  archive date and the retention date. `archived_at` comes from the status history.
- **Retention periods** (`/api/v1/quality/retention-rules/`): one per kind of process, in years
  from the archive date, with the basis it comes from (e.g. the retention schedule) and what should
  happen when it is reached. There are no defaults; only institution-wide roles set them
  (`change_retentionrule`). Processes show `retention_until` and `retention_reached`. CurMan never
  deletes anything; disposal is decided and carried out in the records-management system.
- **Archive package** (`GET /api/v1/quality/processes/{id}/archive-package/`, archived only): a
  ZIP with `dossier/` (PDF, XLSX, JSON), `record/` (status history, snapshots), `decisions/`
  (external decision, judgments, deliberations), `evidence/` (the linked evidence files the
  requester may open) and `manifest.json` (process, retention, evidence list, withheld files and a
  SHA-256 for every file). Individual assessments stay out: they are personal working records and
  the approved judgments are the formal result. Downloads are audited.

