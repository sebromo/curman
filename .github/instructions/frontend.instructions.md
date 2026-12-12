---
applyTo: "frontend/src/**/*.{ts,tsx,json}"
---

Follow [AGENTS.md](../../AGENTS.md). Frontend specifics:

- Put code in `features/<module>/` (screens, components, API calls, tests); share only what is
  reused in `shared/`. Lazy-load route components in `app/App.tsx`.
- Types for API data come from `src/shared/api/schema.d.ts` (generated); never redefine them.
  Call the backend only through `shared/api/client.ts` (CSRF, language, error handling).
- All user-facing text uses `useTranslation(<namespace>)` keys. Add each key to both
  `src/locales/es/<ns>.json` and `src/locales/en/<ns>.json`; plural keys use `_one`/`_other`
  (`_many` also in Spanish). Format values with `shared/i18n/format.ts`.
- Strict TypeScript: no `any`, `@ts-ignore` or unchecked `as` assertions; use type guards.
- Components need accessible labels, roles and keyboard support. Test behavior with Testing Library.
