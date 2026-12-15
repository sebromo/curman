# ADR 0006 — TanStack Query as the cache for server data

- Status: accepted
- Date: 2026-12-15

## Context

AGENTS.md allows a data-fetching cache only with an ADR that shows Carbon or the standard library
cannot do the job. Carbon has no data layer, and React 19 has none either. curman had its own
loader, `useApiData`, plus about 50 hand-written effects that load data, guard against stale
responses with a `cancelled` flag and reload through counters. Each copy repeats the same
handling of races and errors, none of them share requests, and none retries a network failure.

## Decision

- Add `@tanstack/react-query` (one package plus its core, no other dependencies) and keep one
  `QueryClient` in `frontend/src/shared/api/query.ts`. Hooks pass it to `useQuery`
  explicitly, so they also work in tests without a provider; `main.tsx` provides it as well.
- Query functions throw `ApiError` (`apiRequest`, or `unwrap` over the typed client), so screens
  keep showing the backend's own messages.
- Requests are retried twice on network and server errors, never on a 4xx refusal. Data is not
  refetched when the window regains focus; screens reload explicitly after changes.
- The cache is cleared on sign-in and sign-out, so no user sees another user's data.
- `useApiData` and the access context now run on it. Screens with hand-written loading move to
  `useQuery` when they are next changed, together with their move to the typed client.
- `openapi-react-query` was considered and not adopted: it throws the raw error body instead
  of `ApiError`, and `useQuery` with `unwrap(api.GET(...))` is already fully typed.

## Consequences

One more runtime dependency, maintained by the TanStack project and widely used. Requests for the
same data are shared, stale responses are ignored by construction, and transient failures recover
without user action. SWR and React Router loaders were rejected: SWR does the same job with
weaker support for saves, and loaders would need the routes rewritten and do not cover data loaded
inside dialogs.
