# H. Next implementation prompt (prepared, NOT executed)

This prompt targets the highest-priority unfinished functional work: roadmap items P1-1, P1-3,
P1-2 and P1-5, in that order. It is based on the findings in this folder. Give it to the next
development session as written.

---

## CurMan — Academic judgment workflow, evidence requests, process activities and the work dashboard

You are working in the CurMan repository: a Django 6.1 / DRF / PostgreSQL 18 modular monolith
with a React 19 + TypeScript frontend built on the CurMan Design System (IBM Carbon), documented
in `docs/DESIGN-SYSTEM.md`.

Before starting, read:

- `AGENTS.md`;
- `docs/audit/` (especially `TRACEABILITY-MATRIX.md` rows R10, R12, R13, R26 and R28);
- `docs/MODULES.md`, `docs/QUALITY-PROCESSES.md` and `docs/EVALUATION-METHODOLOGY.md`.

Follow every rule in `AGENTS.md`:

- services with `transaction.atomic` and `select_for_update`;
- `PROTECT` foreign keys and database constraints;
- `ScopedViewSet` authorization with tests proving that direct API calls are denied;
- gettext and the `.po` catalog;
- `es`/`en` locale parity;
- regenerating the OpenAPI schema and TypeScript types;
- running `scripts/check.sh`.

Commit only with the owner's authorization, under the configured noreply identity, without AI
co-author trailers.

### 1. Individual valuations, deliberation and quality judgments (P1-1)

**Problem (verified):** `evaluation_engine.EvaluationScore` is unique per
`(evaluation, criterion)` (`backend/apps/evaluation_engine/models.py:249`). One value overwrites
the others, so individual evaluator valuations, the committee deliberation and the approved
judgment cannot be told apart.

**Implement:**

- **`IndividualValuation`:**
  - Fields: evaluation, criterion, evaluator, value (validated against the model's scale
    levels), comment, strengths, opportunities, consulted evidence (links), justification,
    timestamps.
  - Unique on `(evaluation, criterion, evaluator)`.
  - Only assigned evaluators can write it (reuse `EvaluatorAssignment`).
  - Read-only once the evaluation is closed.
- **`Deliberation`:** an append-only committee record per criterion, with participants (committee
  members), agreements, disagreements and observations.
- **`QualityJudgment`** per criterion (and per evaluation as a whole):
  - Content: judgment text, justification, strengths, improvement opportunities, supporting
    evidence links, related indicator observations, responsible person, committee observations.
  - Status: draft → in review → approved, with an `approved` permission.
  - Locked when it leaves draft.
  - Never computed from the average of individual valuations.
  - Keep `EvaluationScore` as the consolidated value the committee sets, and record which
    judgment justified it.
- Migrate the existing scores without loss: each existing score becomes the consolidated value.
  No individual valuations are invented.
- **UI:** a criterion workspace on Carbon components, with tabs Information · Evidence ·
  Participation · Individual valuations · Deliberation · Judgment · History, using the
  `RecordDetail` and `PageHeader` templates from the design system.
- **Tests:**
  - three evaluators on one criterion;
  - an unassigned evaluator is denied;
  - an approved judgment is immutable;
  - approving without the permission fails;
  - the consolidated value is never auto-averaged.

### 2. Evidence request workflow (P1-3)

**Problem (verified):** evidence only has `unverified`, `verified` and `rejected`
(`backend/apps/evidence/models.py:23`). There is no request or correction cycle.

**Implement:**

- An `EvidenceRequest` model with: requester, responsible person or unit, target record (via
  the existing link target registry), due date, instructions.
- Status: requested → received → in review → approved, rejected, or correction requested.
- An `outdated` flag driven by validity dates.
- **Rules:**
  - Rejection and correction require reasons.
  - The responsible person sees "what to fix".
  - Uploading a version to a requested item moves it to "received".
- **UI:** "My evidence requests" and "Requests I made" lists, and the actions with Carbon modals
  and confirmation.
- Add the matching tests.

### 3. Process activities, schedule, meetings and minutes (P1-2)

**Problem (verified):** there is no activity, schedule or minutes model. Committees exist
(`organization.Committee`).

**Implement:**

- **`ProcessActivity`:** process, stage (the process status it belongs to), name, description,
  responsible, participants, start, due, deliverable (evidence link), dependencies, priority, and
  status (pending, in progress, in review, completed, cancelled).
- **`CommitteeMeeting`** with agenda, development notes, decisions, attendance and
  `Commitment`s.
- A commitment converts to an activity through one explicit service call.
- Overdue selectors.
- **UI:** a list view, a calendar-like month view built with design-system components (no new
  library unless justified), and a "My tasks" view.

### 4. Work dashboard (P1-5)

**Problem (verified after Phase II):** `frontend/src/features/home/HomePage.tsx` shows five real,
scoped counts (processes, unverified evidence versions, overdue improvement actions, instruments
pending validation, published indicators), each requested from an existing list or summary
endpoint. It has no personal ("my …") items, because activities and evidence requests do not
exist yet, and it issues one request per tile.

**Implement:**

- A single `/api/v1/dashboard/` selector-backed endpoint. It returns scoped counts with the
  filter parameters needed to open the underlying lists:
  - active processes;
  - my open activities and overdue activities;
  - evidence awaiting my review;
  - evidence requests assigned to me;
  - judgments awaiting approval;
  - overdue improvement actions;
  - indicators without a value for the current academic period.
- Every count must equal the size of the list it links to, and be tested under institution and
  unit scope.
- Replace the per-tile requests in `HomePage.tsx` with this endpoint, keeping the
  design system's `KpiTile` components and the module/permission filtering. No sample or
  placeholder numbers.

### Acceptance

- All of the above work end-to-end in the browser for an institution administrator and for a
  unit-scoped program director. Verify with screenshots at 1440 px and 390 px.
- `scripts/check.sh` passes.
- Documentation updated: `docs/MODULES.md`, the module documents, and the `docs/audit/ROADMAP.md`
  status column.
