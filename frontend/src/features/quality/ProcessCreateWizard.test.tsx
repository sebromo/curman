import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import ProcessCreateWizard from "./ProcessCreateWizard";

afterEach(() => {
  vi.unstubAllGlobals();
});

const page = (results: unknown[]) => ({ body: { count: results.length, results } });
const forbidden = () => ({ status: 403, body: { detail: "No tiene permiso." } });

function renderWizard(
  sources: { programs: () => unknown; units: () => unknown },
  permissions: string[] = ["organization.view_organizationalunit"],
) {
  mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(permissions, [
        moduleInfo("quality_processes"),
        moduleInfo("curriculum"),
        moduleInfo("organization"),
      ]),
    }),
    "GET /api/v1/curriculum/programs/?limit=200": sources.programs as never,
    "GET /api/v1/organization/units/?limit=200": sources.units as never,
    "GET /api/v1/organization/periods/?limit=200": () => page([]),
    "GET /api/v1/quality/processes/?kind=self_evaluation&status=closed&limit=200": () => page([]),
    "GET /api/v1/quality/processes/?kind=self_evaluation&status=archived&limit=200": () => page([]),
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <ProcessCreateWizard kind="self_evaluation" onCancel={vi.fn()} onCreated={vi.fn()} />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("Quality process creation prerequisites", () => {
  it("shows what to configure when there is no subject for the process", async () => {
    renderWizard({ programs: () => page([]), units: () => page([]) });
    expect(await screen.findByText("Unidades organizacionales activas")).toBeVisible();
    expect(screen.getByText("Programas académicos (registrados en Currículo)")).toBeVisible();
    // The user may open the institution structure, but not the curriculum (no permission).
    const links = await screen.findAllByRole("link", { name: "Configurar" });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/institution/structure"]);
    expect(screen.getByRole("button", { name: "Comprobar de nuevo" })).toBeVisible();
    expect(screen.queryByLabelText("Nombre")).not.toBeInTheDocument();
  });

  it("keeps working when one source is not readable, offering only usable subjects", async () => {
    renderWizard({
      programs: forbidden,
      units: () => page([{ id: 4, code: "FAC", name: "Facultad", is_active: true }]),
    });
    const subject = await screen.findByLabelText("Sujeto");
    expect(subject).toHaveValue("institution");
    expect(screen.getByRole("option", { name: "Programa académico" })).toBeDisabled();
    expect(screen.getByRole("option", { name: "FAC — Facultad" })).toBeInTheDocument();
  });

  it("shows the three steps with Carbon's progress indicator, starting on the first", async () => {
    renderWizard({
      programs: () => page([]),
      units: () => page([{ id: 4, code: "FAC", name: "Facultad", is_active: true }]),
    });
    const steps = await screen.findByRole("list", { name: "Pasos para crear el proceso" });
    const items = within(steps).getAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringContaining("Proceso y sujeto"),
      expect.stringContaining("Periodo y alcance temporal"),
      expect.stringContaining("Continuidad histórica"),
    ]);
    expect(within(items[0] as HTMLElement).getByText("Paso actual")).toBeInTheDocument();
  });
});
