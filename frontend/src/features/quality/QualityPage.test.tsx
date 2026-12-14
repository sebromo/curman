import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import QualityPage from "./QualityPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const Q = "/api/v1/quality";
const page = (results: unknown[]) => ({ body: { count: results.length, results } });
const process = {
  id: 5,
  kind: "accreditation",
  subject_kind: "program",
  program: 12,
  responsible_unit: 4,
  name: "Acreditación TDS",
  program_label: "TDS Tecnología en Desarrollo de Software",
  unit_label: "Facultad",
  status: "consolidation",
  framework_version_label: "cna-programas acuerdo-01-2025",
  pin_provisional: true,
  pin_reason: "",
  reference_date: "2027-03-01",
  evaluation_model_label: null,
  external_reference: "",
  submitted_on: null,
  decision: null,
};
const readiness = {
  requirement_count: 3,
  by_status: { ready: 1, not_started: 2, in_progress: 0, not_applicable: 0 },
  ready_percent: 33.3,
  without_evidence: ["C1", "C2"],
  with_unverified_evidence: [],
  findings: { strength: 0, weakness: 0, recommendation: 0, observation: 0 },
  pin_provisional: true,
  transitions: [
    { to: "review", blockers: ["2 requisitos no están listos o marcados como no aplicables."] },
    { to: "evaluation", blockers: [] },
    { to: "cancelled", blockers: [] },
  ],
};

function renderPage() {
  return mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(
        [
          "quality_processes.view_qualityprocess",
          "quality_processes.change_qualityprocess",
          "quality_processes.transition_qualityprocess",
          "quality_processes.add_qualityprocess",
        ],
        [moduleInfo("quality_processes")],
      ),
    }),
    "GET /api/v1/quality/processes/?kind=self_evaluation&limit=10&offset=0": () => page([]),
    "GET /api/v1/quality/processes/?kind=accreditation&limit=10&offset=0": () => page([process]),
    [`GET ${Q}/processes/5/`]: () => ({ body: process }),
    [`GET ${Q}/processes/5/readiness/`]: () => ({ body: readiness }),
    [`GET ${Q}/processes/5/history/`]: () => ({ body: [] }),
    [`GET ${Q}/processes/5/previous-processes/?limit=200`]: () => page([]),
    [`GET ${Q}/findings/?process=5&limit=200`]: () => page([]),
    [`GET ${Q}/processes/5/link-previous-processes/`]: () => page([]),
    [`GET ${Q}/processes/?program=12&kind=accreditation&status=closed&limit=200`]: () => page([]),
    [`GET ${Q}/processes/?program=12&kind=accreditation&status=archived&limit=200`]: () => page([]),
    [`GET ${Q}/requirements/?process=5&limit=50&offset=0`]: () => page([]),
    [`GET ${Q}/participants/?process=5&limit=10&offset=0`]: () => page([]),
    [`GET ${Q}/findings/?process=5&limit=10&offset=0`]: () => page([]),
    "GET /api/v1/curriculum/programs/?limit=200": () =>
      page([{ id: 12, code: "TDS", name: "Tecnología de Desarrollo", unit: 4, is_active: true }]),
    "GET /api/v1/organization/units/?limit=200": () =>
      page([{ id: 4, code: "FAC", name: "Facultad", is_active: true }]),
    "GET /api/v1/organization/periods/?limit=200": () =>
      page([
        {
          id: 2,
          name: "2026-II",
          start_date: "2026-07-01",
          end_date: "2026-12-31",
          is_active: true,
        },
      ]),
    "GET /api/v1/regulatory/process-types/?domain=cna&is_active=true&limit=200": () =>
      page([{ id: 3, code: "CNA", name: "Acreditación de programa", is_active: true }]),
    [`GET ${Q}/processes/?kind=accreditation&status=closed&limit=200`]: () => page([]),
    [`GET ${Q}/processes/?kind=accreditation&status=archived&limit=200`]: () => page([]),
    [`POST ${Q}/processes/`]: () => ({ body: process }),
  });
}

describe("QualityPage", () => {
  it("shows a process with its readiness and blocked transitions", async () => {
    renderPage();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <QualityPage />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("tab", { name: "Acreditación en alta calidad" }));
    await user.click(await screen.findByRole("button", { name: "Abrir" }));

    expect(await screen.findByRole("heading", { name: "Acreditación TDS" })).toBeVisible();
    expect(screen.getByText("(provisional)", { exact: false })).toBeVisible();
    expect(screen.getByText("3 requisitos; 33,3 % listos.")).toBeVisible();
    expect(screen.getByText("2 requisitos aplicables no tienen evidencias.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Pasar a «Revisión»" })).toBeDisabled();
    expect(screen.getByText(/2 requisitos no están listos/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Pasar a «Evaluación»" })).toBeEnabled();
  });

  it("creates a process from the guided form with its academic scope", async () => {
    let payload: unknown;
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({
        body: contextFor(
          ["quality_processes.add_qualityprocess"],
          [moduleInfo("quality_processes")],
        ),
      }),
      "GET /api/v1/quality/processes/?kind=self_evaluation&limit=10&offset=0": () => page([]),
      "GET /api/v1/curriculum/programs/?limit=200": () =>
        page([
          {
            id: 12,
            code: "TDS",
            name: "Tecnología de Desarrollo",
            unit: 4,
            is_active: true,
          },
        ]),
      "GET /api/v1/organization/units/?limit=200": () =>
        page([{ id: 4, code: "FAC", name: "Facultad", is_active: true }]),
      "GET /api/v1/organization/periods/?limit=200": () => page([]),
      "GET /api/v1/regulatory/process-types/?domain=cna&is_active=true&limit=200": () =>
        page([{ id: 3, code: "CNA", name: "Acreditación de programa", is_active: true }]),
      [`GET ${Q}/processes/?kind=accreditation&status=closed&limit=200`]: () =>
        page([
          {
            ...process,
            id: 9,
            name: "Acreditación anterior",
            status: "closed",
          },
        ]),
      [`GET ${Q}/processes/?kind=accreditation&status=archived&limit=200`]: () => page([]),
      [`POST ${Q}/processes/`]: (init) => {
        if (typeof init.body !== "string") throw new Error("Expected a JSON request body.");
        payload = JSON.parse(init.body);
        return { body: { ...process, name: "Acreditación de Tecnología de Desarrollo" } };
      },
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <QualityPage />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole("tab", { name: "Acreditación en alta calidad" }));
    await user.click(screen.getByRole("button", { name: "Crear proceso de calidad" }));
    await user.type(await screen.findByLabelText("Nombre"), "Acreditación TDS");
    await user.selectOptions(screen.getByLabelText("Programa"), "12");
    await user.selectOptions(screen.getByLabelText("Trámite"), "3");
    await user.click(screen.getByRole("button", { name: "Continuar" }));
    await user.type(screen.getByLabelText("Inicio del periodo de observación"), "2024-01-01");
    await user.type(screen.getByLabelText("Fin del periodo de observación"), "2026-12-31");
    await user.click(screen.getByRole("button", { name: "Continuar" }));
    await user.click(await screen.findByLabelText("Acreditación anterior — Cerrado"));
    await user.selectOptions(
      screen.getByLabelText("Relación con los procesos seleccionados"),
      "renewal",
    );
    await user.click(screen.getByRole("button", { name: "Crear proceso" }));

    await vi.waitFor(() => {
      expect(payload).toMatchObject({
        kind: "accreditation",
        subject_kind: "program",
        program: 12,
        process_type: 3,
        name: "Acreditación TDS",
        observation_start: "2024-01-01",
        observation_end: "2026-12-31",
        previous_processes: [9],
        previous_process_relation: "renewal",
      });
    });
  });

  it("lists archived processes with their retention date", async () => {
    mockApi({
      "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
      "GET /api/v1/context/": () => ({
        body: contextFor(
          ["quality_processes.view_qualityprocess"],
          [moduleInfo("quality_processes")],
        ),
      }),
      "GET /api/v1/quality/processes/?kind=self_evaluation&limit=10&offset=0": () => page([]),
      "GET /api/v1/quality/processes/?kind=self_evaluation&status=archived&limit=10&offset=0": () =>
        page([
          {
            ...process,
            kind: "self_evaluation",
            status: "archived",
            archived_at: "2015-02-01T10:00:00Z",
            retention_until: "2025-02-01",
            retention_reached: true,
          },
        ]),
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <QualityPage />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("tab", { name: "Archivados" }));
    expect(await screen.findByText("Plazo de conservación cumplido")).toBeVisible();
    expect(screen.getByText("Acreditación TDS")).toBeVisible();
  });
});
