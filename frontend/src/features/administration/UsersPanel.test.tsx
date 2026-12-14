import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import { UsersPanel } from "./AdministrationPage";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

const accounts = [
  {
    id: 5,
    username: "ana@example.org",
    status: "active",
    is_superuser: false,
    last_login: null,
    person: { id: 1, full_name: "Pérez, Ana", email: "ana@example.org", is_active: true },
    identities: [{ id: 7, provider: "inst", status: "active" }],
    roles: [],
    activation: null,
  },
  {
    id: 9,
    username: "admin",
    status: "active",
    is_superuser: true,
    last_login: null,
    person: null,
    identities: [],
    roles: [],
    activation: null,
  },
];

function setup(permissions: string[], superuser = false) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [moduleInfo("organization")], superuser),
    }),
    "GET /api/v1/auth/options/": () => ({
      body: { password_reset_enabled: true, session_idle_seconds: 1, session_absolute_seconds: 1 },
    }),
    "GET /api/v1/auth/oidc/providers/": () => ({
      body: [{ code: "inst", name: "Universidad", domains: [] }],
    }),
    "GET /api/v1/users/?limit=10&offset=0": () => ({
      body: { count: accounts.length, results: accounts },
    }),
    "POST /api/v1/users/5/revoke-identity/": () => ({ body: accounts[0] }),
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <UsersPanel />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("UsersPanel", () => {
  it("shows accounts with their person, without creating or editing personal data", async () => {
    setup(["identity.view_user"]);
    const link = await screen.findByRole("link", { name: "Pérez, Ana" });
    expect(link).toHaveAttribute("href", "/institution/people?search=ana%40example.org");
    expect(screen.getByText("Operador (superusuario sin persona)")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Crear" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Editar" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Suspender cuenta" })).toBeNull();
  });

  it("revokes one of the account's own institutional identities", async () => {
    const user = userEvent.setup();
    const fetchMock = setup(["identity.view_user", "identity.change_user"]);
    await user.click(await screen.findByRole("button", { name: "Revocar identidad" }));
    const dialog = await screen.findByRole("dialog");
    await user.selectOptions(within(dialog).getByLabelText(/^Identidad/), "7");
    await user.click(within(dialog).getByRole("button", { name: "Revocar identidad" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([path]) => path === "/api/v1/users/5/revoke-identity/",
      );
      expect(call?.[1]?.body).toBe(JSON.stringify({ identity: 7 }));
    });
  });
});
