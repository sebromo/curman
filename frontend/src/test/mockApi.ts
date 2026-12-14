import { vi } from "vitest";

export interface MockResponse {
  status?: number;
  body?: unknown;
}

type Handler = (init: RequestInit) => MockResponse;

/** `fetch(path, init)` from `apiRequest`, or `fetch(Request)` from the typed client. */
async function normalize(input: string | Request, init: RequestInit = {}) {
  if (typeof input === "string") return { path: input, init };
  const url = new URL(input.url);
  const text = await input.text();
  return {
    path: `${url.pathname}${url.search}`,
    init: {
      method: input.method,
      headers: input.headers,
      body: text === "" ? undefined : text,
    } satisfies RequestInit,
  };
}

/** Replaces fetch with a router keyed by "METHOD /path". Unexpected requests fail the test. */
export function mockApi(routes: Record<string, Handler>) {
  // Recorded calls always read (path, init), whichever client made them.
  const fetchMock = vi.fn((path: string, init: RequestInit = {}) => {
    const key = `${init.method ?? "GET"} ${path}`;
    const handler = routes[key];
    if (!handler) return Promise.reject(new Error(`Unexpected request: ${key}`));
    const { status = 200, body } = handler(init);
    return Promise.resolve(
      new Response(status === 204 ? null : JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", async (input: string | Request, init?: RequestInit) => {
    const call = await normalize(input, init);
    return fetchMock(call.path, call.init);
  });
  return fetchMock;
}

export const anonymousSession = { authenticated: false, user: null };

export function sessionFor(preferredLanguage: "es" | "en" = "es") {
  return {
    authenticated: true,
    user: {
      id: 1,
      username: "ana",
      first_name: "Ana",
      last_name: "",
      email: "",
      preferred_language: preferredLanguage,
    },
  };
}

export const readyHealth = { status: "ok" };

export function moduleInfo(code: string, enabled = true, foundational = false) {
  return {
    code,
    name: code,
    name_en: code,
    description: "",
    version: "0.1.0",
    foundational,
    enabled,
    requires: [],
    dependents: [],
    view_permission: "",
  };
}

export function contextFor(
  permissions: string[],
  modules: ReturnType<typeof moduleInfo>[],
  isSuperuser = false,
) {
  return {
    user: sessionFor("es").user,
    is_superuser: isSuperuser,
    permissions,
    modules,
  };
}

/**
 * Finds the alert that contains `text`. Carbon inputs render an empty live region with
 * role="alert" for their character counters, so "the" alert is ambiguous on form screens.
 */
export async function findAlert(text: string | RegExp): Promise<HTMLElement> {
  const { screen, waitFor } = await import("@testing-library/react");
  return waitFor(() => {
    const match = screen
      .getAllByRole("alert")
      .find((el) =>
        typeof text === "string" ? el.textContent.includes(text) : text.test(el.textContent),
      );
    if (!match) throw new Error(`No alert containing ${String(text)}`);
    return match;
  });
}
