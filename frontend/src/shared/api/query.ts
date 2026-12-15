import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "./client";

/** Failures worth retrying: the network or the server, never a refusal (4xx) of the request. */
function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 2;
}

/**
 * The application's one cache of server data (TanStack Query, ADR 0006). Hooks pass it to
 * `useQuery` explicitly, so they work in any render tree, tests included. Cleared when the
 * signed-in user changes, so no one sees another user's data.
 *
 * Query functions throw `ApiError` (`apiRequest`, or `unwrap` over the typed client), so screens
 * show the backend's own message:
 *
 *     useQuery({ queryKey: [...], queryFn: () => unwrap(api.GET("/api/v1/context/")) }, queryClient)
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: shouldRetry,
      // Screens reload explicitly after changes; refetching on focus would reset their state.
      refetchOnWindowFocus: false,
    },
  },
});
