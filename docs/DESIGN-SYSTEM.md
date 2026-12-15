# CurMan Design System

The CurMan Design System is the visual and interaction layer of the frontend. It is built on
**IBM Carbon** (`@carbon/react` 1.x, `@carbon/icons-react` 11.x) with a CurMan theme, and lives in
`frontend/src/design-system/`. This document describes what is implemented.

## Principles

- **Institutional, sober, legible.** The interface is a working tool for quality committees and
  administrators, not a marketing site: neutral surfaces, one brand colour, dense but readable data.
- **State is never conveyed by colour alone.** Every status shows text and an icon; colour is a
  third, redundant signal.
- **Administrative state is not academic judgment.** Status tags describe where a record is in its
  workflow (draft, in review, published…). Scores, grades and quality judgments are values with
  their own presentation and must not be shown as status tags.
- **The backend decides.** Hidden or disabled controls are a convenience; authorization is always
  enforced by the API (see [`AUTHORIZATION.md`](AUTHORIZATION.md)).
- **Bilingual by construction.** Every visible text, including the text Carbon components need
  (pagination, close buttons, password toggles), comes from translation keys.

## Structure

```
frontend/src/design-system/
  styles/
    _config.scss    Carbon Sass configuration (self-hosted IBM Plex Sans, no CDN)
    _theme.scss     CurMan theme: Carbon g10 with CurMan brand overrides
    _tokens.scss    emits Carbon tokens and CurMan layout variables (--cm-*) on :root
    _shell.scss     application shell: header, side navigation, content area, skip link, print
    _patterns.scss  page header, sections, KPI tiles, forms, tables, auth panel, etc.
    index.scss      entry point (imported once by main.tsx)
  components/       React components (below)
  status.ts         record state → semantic tone
  branding.ts       accessible institution colour
  index.ts          public exports: import from "@/design-system"
```

## Theme and tokens

- **Base theme:** Carbon **g10** (light) for content; the header uses **g100** through
  `<Theme theme="g100">`.
- **Brand colour:** CurMan teal. `$teal-70 #0b5c73` is the primary interactive colour (buttons,
  links, focus, selected navigation); `$teal-80 #063745` for hover/active; `$teal-10 #e3f3f8` for
  selected backgrounds. White text on `#0b5c73` has a contrast ratio above 7:1.
- **Overrides** are a Sass map (`curman.$overrides` in `_theme.scss`) merged into g10 and emitted
  as `--cds-*` custom properties, so every Carbon component picks them up.
- **Layout variables** (`_tokens.scss`): `--cm-content-max-width`, `--cm-form-max-width`,
  `--cm-side-nav-width`, `--cm-page-padding`, `--cm-section-gap`, status colours and a chart
  palette `--cm-chart-1…8` reserved for future charts.
- **Typography:** IBM Plex Sans (regular, light, semibold), self-hosted from `@ibm/plex` and bundled
  by Vite. No font is loaded from a CDN (required by the Content Security Policy).
- **Institution colour:** `applyInstitutionColor()` (`branding.ts`) applies the institution's
  configured primary colour to the brand tokens **only if** white text on it reaches 4.5:1
  (WCAG AA); otherwise the CurMan teal stays. Tested in `branding.test.ts`.

## Components

All are exported from `@/design-system`.

| Component | Purpose | Key props | Rules |
| --- | --- | --- | --- |
| `PageHeader` | Top of every screen: breadcrumbs, `h1`, description, actions, context facts | `title`, `description`, `breadcrumbs` (default Home › title; `[]` hides), `actions`, `context` | Exactly one per page; it owns the only `h1`. |
| `Section` | Titled content block (`section` + `h2`/`h3`) | `title`, `description`, `actions`, `level` | Use for every logical group on a page. |
| `StatusTag` | Workflow state as a Carbon Tag with icon and text | `status` (code), `label` (translated), optional `tone`, `size` | Tone comes from `statusTone(code)`; never for scores or judgments. |
| `KpiTile` | One figure with label and explanation, optionally linking to the list behind it | `label`, `value` (pre-formatted), `detail`, `to`, `attention` | Only real figures from the API. Explain what is counted in `detail`. |
| `Notice` | Inline message (Carbon InlineNotification) | `kind` (`error`/`warning`/`info`/`success`), `title`, `children` | Errors use `role="alert"`, others `role="status"`. No links inside (Carbon disallows interactive children). |
| `LoadingState` / `EmptyState` | Loading and empty states for data views | `EmptyState`: `title`, `children` | Every data view shows loading, empty and error states. |
| `ConfirmDialog` | Confirmation for irreversible or sensitive operations | `open`, `title`, `confirmLabel`, `danger`, `busy`, `onConfirm`, `onCancel` | Say what happens and whether it can be undone. |

### `ResourceList` (shared pattern)

`shared/components/ResourceList.tsx` is the standard list screen used by every module:

- titled section, persistent search, Carbon data table, server-side pagination (Carbon
  `Pagination`, translated);
- booleans and ISO dates formatted through `shared/i18n/format.ts`;
- row actions as ghost buttons; an action with `confirm` opens `ConfirmDialog` first, and
  `danger: true` uses the danger style. Publishing, closing evaluations and retiring indicators
  ask for confirmation;
- creation in a Carbon modal. Required fields carry a visible `*` (with a legend) and the
  `required` attribute, are checked before the request with translated messages (the browser's
  own validation bubbles are disabled because they follow the browser language, not CurMan's),
  and server validation errors (`ApiError.fields`) appear next to the field they belong to.
- **choosing a related record.** A relation field is a Carbon `ComboBox`: the user types to
  filter its choices. It loads the first 200 records; when more exist, typing searches the
  server (`?search=`), and a chosen record beyond that page (an edited row's) is fetched on its
  own, so no record is out of reach and none is cleared on save. The chosen id travels in a
  hidden form value, since the visible field holds the record's name.
- **relations without choices.** A relation field declares, through `prerequisite`, where its
  records are configured. When a *required* relation has nothing to choose and cannot be created
  from the form, the dialog shows the `Prerequisites` screen instead of an unusable form. It says
  whether records are missing, exist but are not eligible (the field's endpoint filter, e.g.
  `is_active=true` or `status=published`), are not visible to the user, or belong to a disabled
  module. Optional relations never block.
- **creating a related record in place.** A relation field with `create` (and a user holding
  `create.permission`) shows a **New** button beside the selector. The related form opens in
  the same dialog, with the original form kept mounted (hidden) underneath and a trail in the
  header saying where the user returns. It posts to the normal endpoint, with the same
  validation, and on success returns to the original form with the new record selected and
  announced to screen readers. **Back** and **Esc** return without losing anything. Shared
  definitions for units, unit types, people and committees live in
  `shared/institution/relations.ts`, so every module offers the same behavior.

### `Prerequisites` (shared pattern)

`shared/components/Prerequisites.tsx` lists what a task needs, each item with a status icon and
text (complete, missing, not eligible, no permission, module disabled) and a **Configure** link
when the user may open the screen that manages it. It is shown *before* the user types anything:
in creation dialogs, in a locked section of the Institution area and in the quality-process
wizard. No explanatory text is added next to individual fields.

## Shell and navigation

`app/AppLayout.tsx` uses the Carbon UI Shell: a dark header (menu button on small screens,
institution name/logo, language selector, account and sign-out actions) and a persistent side
navigation. Modules are grouped (`NAV_GROUPS` in `app/features.ts`): *Institution* (first: the
foundational configuration), *Quality and self-evaluation*, *Academic*, *Regulatory references*,
*Administration*. Only enabled modules the
user may view are listed. Administration's sections are menu entries of their own, each a page at
`/administration/<section>` (authentication, modules, users, roles, audit); `/administration`
opens the first one the user may see. A skip link jumps to `<main id="content">`. On small screens the side
navigation becomes an overlay that closes after navigating.

### Institution area

`features/organization/InstitutionPage.tsx` (`/institution/<section>`) holds the foundational
configuration as ordered sections, in the order they build on each other: *essential* —
institution profile, unit types, organizational structure, academic periods — then
*recommended* — people and positions, committees. A side list (a scrolling strip on small
screens) shows each section's number and state; the overview shows the progress of the
essential sections, one card per section with its purpose, and a single call to action for the
next section the user can work on. A section whose base is missing shows its prerequisites
instead of its forms. The Home page shows the same progress, with the next step, to users who
can complete it, until the essential sections are ready. Administration keeps only authentication,
modules, users, roles and audit.

## Page templates

- **List screen:** `PageHeader` + one or more `ResourceList`s.
- **Detail screen:** `PageHeader` with `context` facts and actions + `Section`s; tabs where a
  record has several facets.
- **Dashboard:** `PageHeader` + `Section` with a `cm-kpi-grid` of `KpiTile`s. The home page
  requests a figure only when its module is enabled and the user has the view permission; the
  API scopes every count to the user's organizational units.
- **Sign-in and password pages** (`/login`, `/forgot-password`, `/reset-password`,
  `/accept-invitation`, `/verify-email`): `AuthLayout`, after Carbon's split-screen login
  pattern, outside the application shell. The authentication panel (first in the document, on the
  right on wide screens; form 400 px wide) holds every action: credentials, recovery, institutional
  providers and messages. The visual panel (`aside`) only presents the product over a dark
  overlay on `design-system/assets/auth-background.webp` (CC0; see the README next to it), with
  a plain dark fallback. The institution's logo appears above the form when configured, otherwise
  the CurMan wordmark. Styles in `_auth.scss`, scoped to `.cm-login`: 50/50 above 820 px; a
  compact banner above the form at 820 px and below, smaller at 600 px; no visual panel on
  screens under 500 px high. Entrance fades only with `prefers-reduced-motion: no-preference`.

## Accessibility

- Target: WCAG 2.1 AA. On 2026-12-12 an automated axe-core 4 scan (WCAG 2.0/2.1 A and AA rules)
  of the sign-in page, the home page, all eleven module screens and the creation dialog reported
  no violations. Automated scans do not replace a manual audit with assistive technology.
- Visible focus (Carbon focus token), skip link, one `h1` per page, labelled landmarks and
  sections, `aria-invalid` and associated messages on invalid fields, live regions for loading
  and errors.

## Internationalization

Carbon components receive their texts as props (`backwardText`, `itemsPerPageText`,
`showPasswordLabel`, `iconDescription`…), always from translation keys in
`locales/{es,en}/common.json` (`table.*`, `dialog.*`, `notice.*`, `nav.*`). Do not rely on
Carbon's built-in English defaults.

## Adding Carbon components

Only the Carbon component styles CurMan uses are compiled (about 58 KB of CSS after gzip, versus
roughly 1.3 MB uncompressed for all of Carbon). To use a new Carbon component, add its style
module to `styles/index.scss`, for example:

```scss
@use '@carbon/react/scss/components/date-picker';
```

## Licensing and telemetry

- `@carbon/react`, `@carbon/icons-react`, `@carbon/styles` and `@ibm/telemetry-js`: Apache-2.0.
  IBM Plex fonts (`@ibm/plex`): SIL Open Font License 1.1. Both permit use in CurMan; keep the
  license files that npm installs. "IBM" and "Carbon" are IBM trademarks: CurMan is built with
  Carbon but is not an IBM product and must not be presented as one.
- Carbon packages run the IBM telemetry collector from a `postinstall` script. It only collects
  in CI systems or containers (including `docker build`) and is disabled by
  `IBM_TELEMETRY_DISABLED=true`, which `frontend/Dockerfile` sets. Set it in CI too. Nothing from
  the collector is included in the browser bundle.

## Known limitations

- Every control, table and tag is a Carbon component except the institution's colour picker,
  which stays a native `<input type="color">` because Carbon has none. `_patterns.scss` only
  lays out CurMan's own patterns, all prefixed `cm-` (sections, facts, forms, trees); the
  unprefixed legacy aliases (`.card`, `.facts`, `.inline-form`, `.tree` and others) are gone.
- Collection screens use `ResourceList`, built from Carbon's data table parts (`Table`,
  sortable `TableHeader`, `Search`, `Pagination`) with sorting, search and paging done on the
  server; it does not use the client-side `DataTable` wrapper, which would sort only the page.
- Dark mode and high-contrast themes are not provided (decision below).

## Decision: no dark mode in this release

Dark mode is deliberately **not** shipped. Reasons:

1. The institution's configurable primary colour is accepted only if white text on it reaches
   4.5:1, a check made against the light (g10) surfaces. A dark theme needs a second, validated
   brand map (Carbon g100 + dark overrides) and a second contrast rule for institutional colours;
   shipping it unvalidated would risk failing WCAG 2.2 AA (1.4.3, 1.4.11) for some institutions.
2. WCAG 2.2 AA does not require a dark theme; it requires sufficient contrast, which the light
   theme meets.
3. Users who need it can rely on operating-system high-contrast modes. Charts (Carbon Charts)
   offer their data as a table from the chart toolbar.

Path when requested: add a `g100`-based map with validated dark overrides in `_theme.scss`, emit it
under a `[data-theme="dark"]` scope, extend the institution-colour check to the dark surface, and
offer the choice (default: follow `prefers-color-scheme`) in the user menu.
- The main JavaScript chunk grew from about 389 kB to about 498 kB (155 kB gzip) with Carbon.
