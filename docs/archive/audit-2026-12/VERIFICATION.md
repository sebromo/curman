# G. Verification report

## Environment and method

All commands ran on the developer workstation. Some details about the setup:

- **Database:** a **throwaway PostgreSQL 18 container** published on `127.0.0.1:5433` (as
  `check.sh` expects). It was used so that the operator's running Compose stack and its data
  were never touched.
- **gettext:** GNU gettext is not installed system-wide, so it was used from an extracted copy
  outside the repository.
- **Manual browsing:** Django `runserver`, the Vite dev server, and headless Chromium driven by
  Playwright, installed outside the repository.
- **Data:** a `demo` superuser and the bundled regulatory baseline existed **only** in the
  throwaway database.

## Phase I (read-only audit)

| # | Command | Result |
| --- | --- | --- |
| 1 | `git status`, `git log`, `git stash list`, `git branch -a` | `dev1` = `main` = `a46b2d1`; 14 modified files and 3 untracked paths (in-progress learning-outcomes batch); no stash |
| 2 | `scripts/check.sh` (with local gettext and throwaway DB) | compilemessages OK; `makemigrations --check` → no changes; ruff OK; ruff format OK (200 files); mypy OK (162 files); **pytest 273 passed**; **OpenAPI check FAILED: `openapi/schema.yaml is stale`**, because of the uncommitted backend filter changes; the frontend part did not run because the script stops at the first failure |
| 3 | `npm run check` (frontend) | tsc OK; ESLint OK; Prettier OK; **Vitest 15 files, 93 tests passed** |
| 4 | `vite build` (to a scratch directory) | Succeeded; main chunk 389 kB (123 kB gzip); features split into lazy chunks |
| 5 | `manage.py migrate`, `seed_roles`, `load_regulatory_dataset --actor demo` (throwaway DB) | All migrations applied on an empty database; baseline imported (batch #1) |
| 6 | Playwright page tour, 11 routes × desktop (1440×900) and mobile (390×844) | First run: 12 console errors. HTTP 500 "too many clients" (TD02) and 404 on `/administration` (TD03), both development-only. With `runserver --nothreading`: **0 console errors**. Screenshots reviewed: home, quality, evidence (mobile), regulatory |
| 7 | `curl -sI http://localhost:8090/` and `/api/health/live/` (operator's running stack, read-only) | `/` returns only `Cache-Control: no-cache`; the API returns `X-Frame-Options`, `nosniff`, `Referrer-Policy` (TD01) |
| 8 | `psql … pg_stat_activity` (throwaway DB) | 66 idle connections after the page tour (TD02) |

## Phase I — not executed

| Check | Why |
| --- | --- |
| Docker image builds | Deferred to Phase II verification |
| CI pipelines | There is no CI configuration |
| End-to-end tests | There are none in the repository |
| Backup/restore | There are no scripts |
| Accessibility tooling (axe) | Not available in the project during Phase I |

## Phase II (Carbon design system and fixes), 2026-12-12

Same environment as Phase I. Every result below was produced by a command that was actually run.

| # | Command | Result |
| --- | --- | --- |
| 1 | `scripts/generate-api-types.sh` | Schema and types regenerated (they included the learning-outcomes filter changes) |
| 2 | `scripts/check.sh` (strengthened: + `manage.py check`, production build, `docker compose config`) | **Exit 0.** System check: no issues; migrations: no changes; ruff OK; mypy OK (162 files); **pytest 274 passed**; OpenAPI current; tsc, ESLint, Prettier OK; **Vitest 17 files, 100 tests passed**; build OK; compose config valid |
| 3 | `vite build` | CSS 562 kB (**58.9 kB gzip**, selective Carbon imports; full Carbon was 1.26 MB); main JS chunk **498 kB (155.7 kB gzip)**, up from 389 kB (123 kB gzip); 24 JS chunks (features stay lazy); IBM Plex woff2 subsets bundled locally |
| 4 | `docker build -f frontend/Dockerfile` (temporary tag, removed afterwards) + `nginx -t` inside the image | Image built; config valid; both header snippets present; 30 font files in `assets/` |
| 5 | Production build served through `docker/nginx/` config (scratch copy on port 8095, proxied to dev backend) + `curl -I` | SPA routes: `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, **`Content-Security-Policy`**. API: one copy of each header (upstream duplicates hidden) |
| 6 | Playwright under that CSP: sign-in + 6 routes, desktop and mobile | **0 console errors, 0 CSP violations**; fonts and styles load |
| 7 | Playwright page tour, sign-in + home + 11 module routes × desktop and mobile (Vite dev server) | **0 console errors** (after the Vite proxy fix; before it, `/administration` returned 404) |
| 8 | axe-core 4 (WCAG 2.0/2.1 A + AA tags) on sign-in, home, 11 module screens, account, and the creation dialog after a failed submit | **No violations** after fixing one critical `aria-valid-attr-value` finding on invalid fields (now linked with `aria-describedby`). axe was checked to detect violations on a deliberately broken control page |
| 9 | Mobile 390×844: open menu, navigate | Menu opens as an overlay with all grouped modules; it closes after navigating (TD06 resolved) |

## Phase II — not executed

| Check | Why |
| --- | --- |
| Manual screen-reader audit | Needs a person with assistive technology; axe covers only automated rules |
| Full Compose stack rebuild and restart | The operator's running stack was not touched; the web image was built with a temporary tag and validated in isolation |
| Cross-browser testing | Only Chromium (headless) was available |
| CI | There is still no CI configuration (P1-7) |
