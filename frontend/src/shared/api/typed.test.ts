import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import { ApiError } from "./client";
import { api, unwrap } from "./typed";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const headersOf = (call: unknown[] | undefined) => new Headers((call?.[1] as RequestInit).headers);

describe("typed api client", () => {
  it("fills path and query parameters and sends the interface language", async () => {
    await i18n.changeLanguage("en");
    const fetchMock = mockApi({
      "GET /api/v1/indicators/observations/7/revisions/?limit=10&offset=20": () => ({
        body: { count: 0, results: [] },
      }),
    });

    const page = await unwrap(
      api.GET("/api/v1/indicators/observations/{id}/revisions/", {
        params: { path: { id: 7 }, query: { limit: 10, offset: 20 } },
      }),
    );

    expect(page.count).toBe(0);
    const headers = headersOf(fetchMock.mock.calls[0]);
    expect(headers.get("Accept-Language")).toBe("en");
    expect(headers.get("X-CSRFToken")).toBeNull();
  });

  it("adds the CSRF token to unsafe requests and sends the body as JSON", async () => {
    document.cookie = "csrftoken=token-123";
    const fetchMock = mockApi({
      "POST /api/v1/indicators/definitions/3/new-version/": () => ({ status: 201, body: {} }),
    });

    await unwrap(
      api.POST("/api/v1/indicators/definitions/{id}/new-version/", {
        params: { path: { id: 3 } },
        body: { change_reason: "Nueva fórmula" },
      }),
    );

    const init = fetchMock.mock.calls[0]?.[1];
    expect(headersOf(fetchMock.mock.calls[0]).get("X-CSRFToken")).toBe("token-123");
    expect(typeof init?.body === "string" && JSON.parse(init.body)).toEqual({
      change_reason: "Nueva fórmula",
    });
  });

  it("throws the same ApiError as apiRequest, with field messages", async () => {
    mockApi({
      "PATCH /api/v1/quality/processes/5/": () => ({
        status: 400,
        body: { name: ["Obligatorio."] },
      }),
    });

    const call = unwrap(
      api.PATCH("/api/v1/quality/processes/{id}/", { params: { path: { id: 5 } }, body: {} }),
    );

    await expect(call).rejects.toBeInstanceOf(ApiError);
    await expect(call).rejects.toMatchObject({ status: 400, fields: { name: "Obligatorio." } });
  });

  it("reports a network failure as a translated ApiError", async () => {
    await i18n.changeLanguage("es");
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("offline")));

    await expect(
      unwrap(api.GET("/api/v1/quality/processes/{id}/", { params: { path: { id: 1 } } })),
    ).rejects.toMatchObject({ status: 0, message: i18n.t("errors.network") });
  });
});
