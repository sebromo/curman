# F. Design system audit (state before Phase II)

| Question | Finding | Evidence |
| --- | --- | --- |
| Are Carbon dependencies installed? | **No.** No `@carbon/*` package in `package.json` or `package-lock.json`. | `grep -c node_modules/@carbon package-lock.json` → 0 (VERIFIED) |
| Which Carbon packages and versions are used? | None. | VERIFIED |
| Are official components used? | No. All controls are native HTML: 67 `<button>`, 58 `<input>`, 20 `<select>`, 15 `<textarea>`, 24 `<form>` and 8 `<table>` occurrences in feature, shared and app code. | VERIFIED |
| Are design tokens centralized? | Partially. `styles/app.css` defines 9 custom properties: primary, primary-contrast, surface, background, text, muted, border, error and ok. No warning or info colours, no spacing, type or elevation scales. | `frontend/src/styles/app.css:1-11` (VERIFIED) |
| Typography and spacing rules? | No scale. Sizes and margins are ad hoc per selector. The system font stack is inherited. | VERIFIED |
| CurMan-specific theme? | No. The institution's `primary_color` overrides `--color-primary` at runtime (`app/AppLayout.tsx`). | VERIFIED |
| Do global layouts follow a design system? | No. The header holds a wrapping link row, and the main column has a fixed max width (about 900 px). | screenshots `desktop-*.png` (VERIFIED) |
| Are components adapted consistently? | No. Pills, buttons and badges are styled per page. The `secondary` button class had no CSS rule in the committed code. | VERIFIED |
| Do pages use incompatible visual systems? | There is only one visual system (the ad-hoc stylesheet), so nothing conflicts, but nothing is systematic either. | VERIFIED |
| Is the implementation complete or superficial? | **Absent.** The "Carbon-based design system" mentioned in earlier discussion was never implemented in this repository. | VERIFIED |

## Strengths to preserve

- **Accessibility basics are present:**
  - a skip link;
  - labelled fields (tests query by label);
  - `role="tablist"`/`aria-selected` tabs;
  - `role="alert"` errors and visible focus outlines (`:focus-visible`).
- **No hardcoded user-facing text.** An ESLint rule enforces this, and the i18n parity test
  passes.
- **Permission-aware navigation:** `useAccess().can` and `isModuleEnabled` decide which
  modules appear.
- **Data access is centralized** in `shared/api/client.ts`, with CSRF and Accept-Language
  handling.

## Risks for a Carbon integration

- **React 19:** `@carbon/react` 1.x declares peer support for React 19. Verify on install.
- **Sass:** Carbon styles need `sass` (or `sass-embedded`). Vite compiles it natively once the
  package is present.
- **Telemetry:** Carbon packages include IBM telemetry (`@ibm/telemetry-js`), which collects
  anonymized usage metadata when installing in CI. Disable it with `IBM_TELEMETRY_DISABLED=true`.
- **Tests:**
  - Tests query by role and label. Carbon components keep native labels and roles.
  - Some DOM structures change. For example, a Carbon `Select` wraps the `<select>`, and
    `DataTable` adds toolbar wrappers.
- **Bundle size:** import components individually (tree-shakeable ESM) and keep feature routes
  lazy.
