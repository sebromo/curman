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

## Permissions (scoped to the process's responsible unit)

`view/add/change_qualityprocess`, `transition_qualityprocess`, `approve_qualityprocess`,
`add/change_participant`, `change_requirement`, `add/change_finding`, `add_externaldecision`.
Participation in a process never grants permissions.

## Not implemented

Peer-visit scheduling, CNA/MEN report templates (the dossier is data; PDF/Excel exports render it),
automatic reminders before accreditation/registration expiry (the decision stores `valid_until`;
notifications can use it).
