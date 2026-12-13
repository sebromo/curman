import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import { ApiError, apiRequest } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

function headersOf(call: unknown[] | undefined): Record<string, string> {
  const init = call?.[1] as RequestInit | undefined;
  return (init?.headers ?? {}) as Record<string, string>;
}

describe("apiRequest", () => {
  it("sends the interface language and does not add a CSRF token to safe requests", async () => {
    document.cookie = "csrftoken=token-123";
    await i18n.changeLanguage("en");
    const fetchMock = mockApi({ "GET /api/x": () => ({ body: { ok: true } }) });

    await apiRequest("/api/x");

    const headers = headersOf(fetchMock.mock.calls[0]);
    expect(headers["Accept-Language"]).toBe("en");
    expect(headers["X-CSRFToken"]).toBeUndefined();
  });

  it("sends the CSRF token and a JSON body on unsafe requests", async () => {
    document.cookie = "csrftoken=token-123";
    const fetchMock = mockApi({ "POST /api/x": () => ({ body: { ok: true } }) });

    await apiRequest("/api/x", { method: "POST", body: { a: 1 } });

    const [, init] = fetchMock.mock.calls[0] ?? [];
    expect(headersOf(fetchMock.mock.calls[0])["X-CSRFToken"]).toBe("token-123");
    expect((init as RequestInit).body).toBe('{"a":1}');
    expect((init as RequestInit).credentials).toBe("same-origin");
  });

  it("returns undefined for 204 responses", async () => {
    mockApi({ "POST /api/x": () => ({ status: 204 }) });
    await expect(apiRequest("/api/x", { method: "POST" })).resolves.toBeUndefined();
  });

  it("surfaces the localized message returned by the backend", async () => {
    mockApi({ "GET /api/x": () => ({ status: 400, body: { detail: "Mensaje del servidor" } }) });
    await expect(apiRequest("/api/x")).rejects.toMatchObject({
      status: 400,
      message: "Mensaje del servidor",
    });
  });

  it("surfaces a rule violation returned as a plain list of messages", async () => {
    mockApi({
      "POST /api/x": () => ({ status: 400, body: ["No puede validar sus propios datos."] }),
    });
    await expect(apiRequest("/api/x", { method: "POST" })).rejects.toMatchObject({
      status: 400,
      message: "No puede validar sus propios datos.",
      fields: {},
    });
  });

  it("falls back to a translated generic message", async () => {
    mockApi({ "GET /api/x": () => ({ status: 500 }) });
    const error = await apiRequest("/api/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe(i18n.t("errors.generic"));
  });

  it("reports network failures with a translated message", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("offline")));
    await expect(apiRequest("/api/x")).rejects.toMatchObject({
      status: 0,
      message: "No fue posible conectar con el servidor.",
    });
  });
});
