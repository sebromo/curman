import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import FeatureGuard from "@/app/FeatureGuard";
import { FEATURES } from "@/app/features";

import AuthenticationPage from "./AuthenticationPage";

function authenticationFeature() {
  const found = FEATURES.find((f) => f.path === "administration/authentication");
  if (!found) throw new Error("authentication feature not registered");
  return found;
}
const feature = authenticationFeature();

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const provider = {
  code: "uni",
  name: "Universidad",
  configured_in: "database",
  enabled: false,
  issuer: "https://idp.example.edu",
  discovery_url: "",
  client_id: "curman",
  token_auth_method: "client_secret_basic",
  scopes: "openid email profile",
  audience: "",
  allowed_domains: ["example.edu"],
  allow_superuser: false,
  secret_set: true,
  secret_set_at: "2026-12-15T10:00:00Z",
  validated_at: null,
  sign_in_tested_at: null,
  linked_identities: 0,
  redirect_uri: "https://curman.example/api/v1/auth/oidc/uni/callback/",
  updated_at: "2026-12-15T10:00:00Z",
  updated_by: "admin",
};

const status = (confirmed: boolean) => ({
  confirmed_until: confirmed ? "2999-01-01T00:00:00Z" : null,
  secrets_key_configured: true,
  local_sign_in: true,
});

function renderPage(superuser: boolean, routes: Parameters<typeof mockApi>[0] = {}) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("en") }),
    "GET /api/v1/context/": () => ({
      body: contextFor([], [moduleInfo("identity", true, true)], superuser),
    }),
    "GET /api/v1/modules/": () => ({ body: [] }),
    "GET /api/v1/auth-config/": () => ({ body: status(false) }),
    "GET /api/v1/auth-config/providers/": () => ({ body: [provider] }),
    "GET /api/v1/auth-config/providers/uni/checks/": () => ({ body: [] }),
    "GET /api/v1/auth-config/providers/uni/history/": () => ({ body: [] }),
    ...routes,
  });
  render(
    <MemoryRouter initialEntries={["/administration/authentication"]}>
      <AuthProvider>
        <AccessProvider>
          <Routes>
            <Route
              path="administration/authentication/*"
              element={
                <FeatureGuard feature={feature}>
                  <AuthenticationPage />
                </FeatureGuard>
              }
            />
          </Routes>
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("AuthenticationPage", () => {
  it("is not offered to administrators who are not superusers", async () => {
    renderPage(false);
    expect(await screen.findByRole("alert")).toHaveTextContent("Access unavailable");
    expect(screen.queryByText("Identity providers")).not.toBeInTheDocument();
  });

  it("lists providers and shows the callback URI and test results", async () => {
    const fetchMock = renderPage(true, {
      "POST /api/v1/auth-config/providers/uni/test/": () => ({
        body: {
          ok: false,
          results: [
            { check: "discovery_reachable", outcome: "ok", detail: "" },
            { check: "issuer_matches", outcome: "fail", detail: "https://other" },
          ],
        },
      }),
    });
    const user = userEvent.setup();
    const row = (await screen.findByText("Universidad")).closest("tr");
    expect(row).not.toBeNull();
    await user.click(within(row as HTMLElement).getByRole("button", { name: "Manage" }));

    expect(await screen.findByText(provider.redirect_uri)).toBeVisible();
    expect(screen.getByText(/Set on .* \(never shown\)/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Enable" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Test discovery" }));
    expect(await screen.findByText("Issuer matches exactly")).toBeVisible();
    expect(screen.getByText("https://other")).toBeVisible();
    expect(fetchMock.mock.calls.some(([path]) => path.endsWith("/uni/test/"))).toBe(true);
  });

  it("asks for the password before saving a new provider and never shows the secret", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = renderPage(true, {
      "POST /api/v1/auth-config/confirm/": () => ({ body: status(true) }),
      "POST /api/v1/auth-config/providers/": () => ({
        status: 201,
        body: { ...provider, code: "new", name: "New" },
      }),
      "GET /api/v1/auth-config/providers/new/checks/": () => ({ body: [] }),
      "GET /api/v1/auth-config/providers/new/history/": () => ({ body: [] }),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add provider" }));

    const confirm = await screen.findByRole("dialog", { name: "Confirm it's you" });
    await user.type(within(confirm).getByLabelText("Your password"), "pw");
    await user.click(within(confirm).getByRole("button", { name: "Confirm" }));

    const form = await screen.findByRole("dialog", { name: "Add provider" });
    await user.type(within(form).getByLabelText("Code"), "new");
    await user.type(within(form).getByLabelText("Name shown on the sign-in page"), "New");
    await user.type(within(form).getByLabelText("Issuer"), "https://idp.example.edu");
    await user.type(within(form).getByLabelText("Client ID"), "curman");
    await user.type(within(form).getByLabelText("Client secret"), "s3cret");
    await user.click(within(form).getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add provider" })).not.toBeInTheDocument();
    });
    const create = fetchMock.mock.calls.find(
      ([path, init]) => path === "/api/v1/auth-config/providers/" && init?.method === "POST",
    );
    expect(create).toBeDefined();
    const sent = create?.[1]?.body;
    expect(typeof sent).toBe("string");
    const body: unknown = JSON.parse(typeof sent === "string" ? sent : "{}");
    expect(body).toMatchObject({ code: "new", client_secret: "s3cret", allowed_domains: [] });
    expect(screen.queryByText("s3cret")).not.toBeInTheDocument();
  });
});
