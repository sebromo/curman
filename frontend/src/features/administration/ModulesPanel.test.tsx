import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import { ModulesPanel } from "./AdministrationPage";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

function renderPanel(permissions: string[], modules: unknown[], extra = {}) {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({ body: contextFor(permissions, [moduleInfo("evidence")]) }),
    "GET /api/v1/modules/": () => ({ body: modules }),
    ...extra,
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ModulesPanel />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("ModulesPanel", () => {
  it("lets authorized administrators disable a module and shows the new state", async () => {
    document.cookie = "csrftoken=tok";
    const fetchMock = renderPanel(
      ["module_registry.change_modulestate"],
      [moduleInfo("organization", true, true), moduleInfo("evidence")],
      {
        "POST /api/v1/modules/evidence/disable/": () => ({
          body: [moduleInfo("organization", true, true), moduleInfo("evidence", false)],
        }),
      },
    );
    const user = userEvent.setup();

    expect(await screen.findByText("Fundamental")).toBeVisible();
    // foundational modules offer no toggle
    expect(await screen.findAllByRole("button", { name: /Desactivar|Activar/ })).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Desactivar" }));

    expect(await screen.findByText("Desactivado")).toBeVisible();
    expect(screen.getByRole("button", { name: "Activar" })).toBeVisible();
    expect(
      fetchMock.mock.calls.some(([path]) => path === "/api/v1/modules/evidence/disable/"),
    ).toBe(true);
  });

  it("shows the backend's reason when a module cannot be disabled", async () => {
    document.cookie = "csrftoken=tok";
    renderPanel(["module_registry.change_modulestate"], [moduleInfo("evidence")], {
      "POST /api/v1/modules/evidence/disable/": () => ({
        status: 400,
        body: { detail: "Modules that depend on it are still enabled: improvement_plans." },
      }),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Desactivar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("still enabled");
  });

  it("offers no toggles to users who cannot change modules", async () => {
    renderPanel(["module_registry.view_modulestate"], [moduleInfo("evidence")]);
    expect(await screen.findByText("Activo")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Desactivar|Activar/ })).not.toBeInTheDocument();
  });
});
