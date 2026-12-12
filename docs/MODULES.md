# Modules

## Implemented

| Module | Kind | Contents | Depends on |
| --- | --- | --- | --- |
| `identity` | foundational | Custom `User` (with `preferred_language`), session/login/logout/language API, locale middleware, Django admin integration | — |
| `regulatory_framework` | foundational | Instruments, relations, frameworks, versions, node types and nodes; publication services; Django admin | `identity` (publisher, user model) |
| `common` (not a module) | support | Liveness and readiness endpoints | — |

`identity` deliberately has no institutional-person model: accounts and people are separate
concepts and will be linked explicitly by the organization module.

## Planned (not implemented)

Foundational (always on): organization and personnel, access control (roles, scoped permissions),
module registry, audit, institutional configuration.

Functional (enable/disable per institution): evidence, evaluation engine, curriculum, learning
outcomes (RAP/RAA), self-evaluation, high-quality accreditation, qualified registration,
improvement plans, surveys, indicators and reporting, integrations (SIS/LMS).

Tentative dependency direction (to be finalized and enforced when each module is built):

```
self_evaluation ─┬─> regulatory_framework, organization, evidence, evaluation_engine
accreditation ───┤
qualified_reg. ──┴─> + curriculum
learning_outcomes ──> curriculum
improvement_plans ──> organization, evidence
indicators ─────────> any module's public selectors
```

## Rules for adding a module

1. Create `backend/apps/<module>/` with models, `services.py`, `selectors.py`, serializers,
   views, `urls.py`, tests. Register in `INSTALLED_APPS` and `config/urls.py`.
2. Create `frontend/src/features/<module>/` and `src/locales/{es,en}/<module>.json`; register the
   namespace in `shared/i18n/index.ts` and lazy-load its routes.
3. Declare its dependencies here. No circular dependencies; other modules call its services and
   selectors only.
4. Keep foreign keys `PROTECT`; add constraints; write migrations; add authorization tests.
5. Update this document in the same change.

Runtime enable/disable (module registry) is not implemented yet; until it exists every installed
module is always active.
