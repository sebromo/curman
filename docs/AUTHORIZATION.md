# Authorization

Authentication identifies; authorization decides. Every rule below is enforced in the backend;
the frontend only hides what the user cannot do.

## Model

- **Permission**: a Django permission `app_label.codename` (e.g. `evidence.verify_evidenceversion`).
  Each module defines its own, including custom ones for workflow steps.
- **Role**: a named set of permissions (`access_control.Role`). System roles are created and
  refreshed by `manage.py seed_roles` and editable only by superusers.
- **Role assignment**: user + role + scope + validity dates (`start_date`, `end_date`), revocable.
  Scope is either the whole **institution** or an **organizational unit and all its descendants**
  (materialized-path prefix match). Expired, future, revoked assignments and inactive accounts
  grant nothing.
- **Superuser**: created only by the operator (`createsuperuser`); passes every permission check
  but is still blocked by disabled modules.
- Organizational facts (committee membership, appointments, affiliation) are **not** permissions.

## Decision point

`access_control.services.has_permission(user, perm, unit=None)`:

- `unit=None`: true if any active assignment grants `perm` (used for list endpoints, which are
  then filtered by scope with `scope_q`).
- `unit` given: true only if a grant is institution-wide or its unit is an ancestor-or-self.

`has_institution_scope(user, perm)` is required for root-level operations (creating root units,
institution-wide assignments, user administration, role editing). Services call `require()` /
`require_institution_scope()` themselves, so the rules hold outside HTTP (commands, tests).

## Request pipeline

`ScopedViewSet` / `ScopedReadOnlyViewSet` enforce, in order: authentication → module enabled →
role permission for the action → object-level scope (rows outside scope are 404) → scope on the
target unit when creating or moving a row → audit of create/update.

## Delegation rules (anti-escalation)

- Assigning a role over a unit requires `access_control.add_roleassignment` over that unit;
  institution-wide assignment requires it institution-wide. Same for revocation
  (`change_roleassignment`).
- The assigner must hold **every permission of the role** over the same scope.
- Editing roles requires institution scope, and the editor can only include permissions they hold
  institution-wide. System roles: superusers only.
- Overlapping active assignments (same user, role and scope, with periods that share at least one
  day) are refused by the database constraint `access_assignment_no_overlap`, and assignments to
  inactive accounts by the service. Every assignment and revocation is audited.

## People and accounts

- People (`/api/v1/people/`) follow the ordinary `organization.*_person` permissions. Opening an
  account needs `identity.add_user` institution-wide; changing a person who has an account (their
  e-mail is the username) and every account operation (`/api/v1/users/{id}/…`: activate,
  suspend, deactivate, reactivate, resend activation, set password, register or revoke an
  institutional identity) need `identity.change_user` institution-wide. Seeing account details
  needs `identity.view_user`. A first position recorded with a new person needs
  `organization.add_appointment` over its unit.
- Nobody changes their own account's or their own person's status. Only superusers act on a
  superuser's account or on the person a superuser belongs to.
- Authentication is not authorization: a successful password or OpenID Connect sign-in only
  identifies an active account of an active person; what it may do still comes from its role
  assignments.

## Default roles (`seed_roles`)

| Code | Purpose |
|---|---|
| `institutional_admin` | All permissions of all modules |
| `quality_coordinator` | Evidence, evaluation, improvement plans; edit curriculum/outcomes; read regulatory, audit |
| `regulatory_steward` | Regulatory content, validation, import, publication — **not** official verification |
| `program_director` | Evidence, plans, curriculum, outcomes for their program (assign with unit scope) |
| `evaluator` | Score evaluations, add evidence |
| `reviewer` | Read-only across modules |

Role contents are institutional decisions; adjust them through the role administration screen.

## Tests

`backend/apps/access_control/tests/` covers scope inheritance, out-of-scope refusals, escalation,
institution-wide operations, expired/revoked grants, inactive accounts and direct API calls that
must fail; each module's tests cover its own endpoints.
