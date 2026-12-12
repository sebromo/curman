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
        ],
        [moduleInfo("quality_processes")],
      ),
    }),
    "GET /api/v1/quality/processes/?kind=self_evaluation&limit=10&offset=0": () => page([]),
    "GET /api/v1/quality/processes/?kind=accreditation&limit=10&offset=0": () => page([process]),
    [`GET ${Q}/processes/5/`]: () => ({ body: process }),
    [`GET ${Q}/processes/5/readiness/`]: () => ({ body: readiness }),
    [`GET ${Q}/processes/5/history/`]: () => ({ body: [] }),
    [`GET ${Q}/requirements/?process=5&limit=50&offset=0`]: () => page([]),
    [`GET ${Q}/participants/?process=5&limit=10&offset=0`]: () => page([]),
    [`GET ${Q}/findings/?process=5&limit=10&offset=0`]: () => page([]),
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
});
