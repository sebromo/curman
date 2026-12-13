import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import InstitutionPage from "./InstitutionPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

type Status = "complete" | "missing" | "inactive_only" | "no_permission";

function area(
  code: string,
  status: Status,
  { mandatory = true, requires = [] as string[], canAdd = true } = {},
) {
  const visible = status !== "no_permission";
  return {
    code,
    mandatory,
    requires,
    status,
    total: visible ? (status === "missing" ? 0 : 1) : null,
    active: visible ? (status === "complete" ? 1 : 0) : null,
    can_view: visible,
    can_add: canAdd,
  };
}

const NEW_INSTITUTION = [
  area("institution", "complete"),
  area("unit_types", "missing"),
  area("units", "missing", { requires: ["unit_types"] }),
  area("periods", "missing"),
  area("people", "missing", { mandatory: false }),
  area("committees", "missing", { mandatory: false, requires: ["units"] }),
];

function renderAt(path: string, areas: unknown[], routes: Parameters<typeof mockApi>[0] = {}) {
  mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(["organization.view_organizationalunit"], [moduleInfo("organization")]),
    }),
    "GET /api/v1/organization/setup-status/": () => ({ body: areas }),
    ...routes,
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AccessProvider>
          <Routes>
            <Route path="institution/*" element={<InstitutionPage />} />
          </Routes>
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("Institution hub", () => {
  it("lists the foundational sections in order, with progress and the next step", async () => {
    renderAt("/institution", NEW_INSTITUTION);
    const nav = await screen.findByRole("navigation", {
      name: "Secciones de la configuración institucional",
    });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual([
      "Resumen",
      "1Perfil institucional",
      "2Tipos de unidad",
      "3Estructura organizacional",
      "4Periodos académicos",
      "5Personas y cargos",
      "6Comités",
    ]);
    expect(screen.getByText("1 de 4 secciones esenciales listas")).toBeVisible();
    // The next step is the first essential section that can be worked on now.
    expect(screen.getByRole("link", { name: "Continuar con: Tipos de unidad" })).toHaveAttribute(
      "href",
      "/institution/unit-types",
    );
    // A section waiting for another one says which.
    expect(screen.getByText("Primero: Tipos de unidad")).toBeVisible();
  });

  it("shows what a section needs instead of its form while its base is missing", async () => {
    renderAt("/institution/structure", NEW_INSTITUTION);
    expect(await screen.findByText("Sin registros")).toBeVisible();
    expect(screen.getByRole("link", { name: "Configurar" })).toHaveAttribute(
      "href",
      "/institution/unit-types",
    );
    expect(screen.queryByRole("button", { name: "Crear" })).not.toBeInTheDocument();
    expect(
      within(
        screen.getByRole("navigation", { name: "Secciones de la configuración institucional" }),
      ).getByRole("link", {
        name: /Estructura organizacional/,
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("opens a section once its base exists", async () => {
    renderAt(
      "/institution/structure",
      [area("unit_types", "complete"), area("units", "missing", { requires: ["unit_types"] })],
      {
        "GET /api/v1/organization/units/?limit=10&offset=0": () => ({
          body: { count: 0, results: [] },
        }),
      },
    );
    expect(await screen.findByRole("heading", { name: "Unidades organizacionales" })).toBeVisible();
  });

  it("offers only the sections the user may see or configure", async () => {
    renderAt("/institution", [
      area("institution", "complete", { canAdd: false }),
      area("unit_types", "no_permission", { canAdd: false }),
      area("units", "complete", { canAdd: false }),
    ]);
    const nav = await screen.findByRole("navigation", {
      name: "Secciones de la configuración institucional",
    });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Resumen", "1Estructura organizacional"]);
    // Nothing the user could do next: no call to action.
    expect(screen.queryByRole("link", { name: /Continuar con/ })).not.toBeInTheDocument();
  });
});
