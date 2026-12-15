import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { contextFor, mockApi, moduleInfo, readyHealth, sessionFor } from "@/test/mockApi";

import App from "./App";

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderAt(path: string, context: ReturnType<typeof contextFor>) {
  mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({ body: context }),
    "GET /api/health/ready/": () => ({ body: readyHealth }),
    "GET /api/v1/evidence/items/?limit=10&offset=0": () => ({ body: { count: 0, results: [] } }),
    "GET /api/v1/evidence/versions/?limit=10&offset=0": () => ({ body: { count: 0, results: [] } }),
  });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

const modules = [
  moduleInfo("organization", true, true),
  moduleInfo("evidence"),
  moduleInfo("curriculum", false),
  moduleInfo("module_registry", true, true),
];

describe("module- and permission-aware navigation", () => {
  it("only offers enabled modules the user may view", async () => {
    renderAt(
      "/",
      contextFor(["evidence.view_evidenceitem", "curriculum.view_academicprogram"], modules),
    );

    expect(await screen.findByRole("link", { name: "Evidencias" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Currículo" })).not.toBeInTheDocument(); // disabled
    expect(screen.queryByRole("link", { name: "Configuración" })).not.toBeInTheDocument(); // no permission
    expect(screen.queryByRole("button", { name: "Administración" })).not.toBeInTheDocument();
  });

  it("offers everything enabled to superusers", async () => {
    renderAt("/", contextFor([], modules, true));

    expect(await screen.findByRole("link", { name: "Configuración" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Currículo" })).not.toBeInTheDocument();
  });

  it("lists the administration sections directly under Administration", async () => {
    renderAt("/", contextFor([], [...modules, moduleInfo("identity", true, true)], true));

    expect(await screen.findByRole("button", { name: "Administración" })).toBeVisible();
    for (const name of ["Autenticación", "Módulos"]) {
      expect(screen.getByRole("link", { name })).toHaveAttribute(
        "href",
        name === "Módulos" ? "/administration/modules" : "/administration/authentication",
      );
    }
    // The sections whose modules are off here are not offered; there is no inner "Administración".
    expect(screen.queryByRole("link", { name: "Auditoría" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Administración" })).not.toBeInTheDocument();
  });

  it("opens the first section the user may see at /administration", async () => {
    renderAt("/administration", contextFor(["module_registry.view_modulestate"], modules));
    expect(await screen.findByRole("heading", { name: "Módulos", level: 2 })).toBeVisible();
    expect(screen.getByRole("link", { name: "Módulos" })).toHaveAttribute("aria-current", "page");
  });

  it("marks only the current feature as active, not features sharing a name prefix", async () => {
    renderAt(
      "/evidence-requests",
      contextFor(["evidence.view_evidenceitem", "evidence.view_evidencerequest"], modules),
    );
    const current = await screen.findByRole("link", { name: "Solicitudes de evidencia" });
    expect(current).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Evidencias" })).not.toHaveAttribute("aria-current");
  });

  it("renders an authorized feature route", async () => {
    renderAt("/evidence", contextFor(["evidence.view_evidenceitem"], modules));
    expect(await screen.findByRole("heading", { name: "Evidencias", level: 1 })).toBeVisible();
  });

  it("blocks direct navigation to a disabled module", async () => {
    renderAt("/curriculum", contextFor(["curriculum.view_academicprogram"], modules));
    expect(await screen.findByRole("alert")).toHaveTextContent("Acceso no disponible");
  });

  it("blocks direct navigation without permission", async () => {
    renderAt("/evidence", contextFor([], modules));
    expect(await screen.findByRole("alert")).toHaveTextContent("Acceso no disponible");
  });
});
