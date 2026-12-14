# GitHub Copilot instructions — CurMan

The authoritative project instructions are in [`AGENTS.md`](../AGENTS.md). Read and follow them;
this file only repeats the points that matter most and must never contradict `AGENTS.md`.

- CurMan is a Django + DRF + PostgreSQL modular monolith with a React + TypeScript (strict) + Vite
  frontend, deployed with Docker Compose and Nginx. Do not add Redis, Celery, microservices or other
  infrastructure.
- The core is the data pipeline: user-defined tables (master tables), file import, views,
  then Carbon Charts, indicators and reports. Never build integrations with SIS, LMS, survey
  platforms or other systems; users bring data in through the UI. Surveys are imported
  (questions plus responses or a summary), never deployed as forms from curman.
- Keep the stack lean: Carbon components and Carbon Charts only on the frontend, Django/DRF
  built-ins on the backend. No React Flow, other chart libraries or pandas.
- Respect module boundaries: use another module's services/selectors, not its models' internals.
  No business logic in signals, serializers, views or React components.
- Enforce authorization and module state in the backend; never rely on hidden UI.
- Spanish is the default language, English is supported. No hardcoded UI text: use translation keys
  in both `frontend/src/locales/es` and `en`; use `gettext` in the backend; format values with
  `shared/i18n/format.ts`.
- Regulatory content is versioned data, never code. Published framework versions are immutable.
  Translations never replace official original text.
- Use `on_delete=PROTECT`, database constraints and Django migrations. Test against PostgreSQL.
- Run `scripts/check.sh` before finishing. Never commit secrets.

Area-specific guidance: [`instructions/backend.instructions.md`](instructions/backend.instructions.md),
[`instructions/frontend.instructions.md`](instructions/frontend.instructions.md).
