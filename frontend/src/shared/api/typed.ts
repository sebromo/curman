import createClient from "openapi-fetch";
import type { Middleware } from "openapi-fetch";

import i18n from "@/shared/i18n";

import { ApiError, apiErrorFrom, readCookie } from "./client";
import type { paths } from "./schema";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** Same conventions as `apiRequest`: language, CSRF token, cookies. */
const conventions: Middleware = {
  onRequest({ request }) {
    request.headers.set("Accept", "application/json");
    request.headers.set("Accept-Language", i18n.language);
    if (!SAFE_METHODS.has(request.method)) {
      const token = readCookie("csrftoken");
      if (token) request.headers.set("X-CSRFToken", token);
    }
    return request;
  },
};

/**
 * Typed API client generated from the OpenAPI schema: paths, path and query parameters, request
 * bodies and responses are checked by the compiler. Prefer it to `apiRequest` in new code.
 *
 *     const { data } = await api.GET("/api/v1/indicators/definitions/{id}/", {
 *       params: { path: { id } },
 *     });
 */
export const api = createClient<paths>({
  // The API is same-origin; an absolute base also lets Request objects work outside a browser.
  baseUrl: globalThis.location.origin,
  credentials: "same-origin",
  // Resolved on every call so tests can replace the global fetch.
  fetch: (request) => globalThis.fetch(request),
});
api.use(conventions);

interface Result<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/**
 * Unwraps a typed call: returns its data or throws the same `ApiError` as `apiRequest`, so
 * screens handle both clients alike.
 *
 *     const definition = await unwrap(api.GET(...));
 */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  let result: Result<T>;
  try {
    result = await call;
  } catch {
    throw new ApiError(0, i18n.t("errors.network"));
  }
  if (!result.response.ok) throw apiErrorFrom(result.response.status, result.error);
  return result.data as T;
}
