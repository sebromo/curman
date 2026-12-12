import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import EvaluationPage from "./EvaluationPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const B = "/api/v1/evaluation";
const page = (results: unknown[]) => ({ body: { count: results.length, results } });
const progress = {
  leaf_count: 2,
  scored: 1,
  not_applicable: 0,
  missing: ["C2"],
  percent: 50,
  by_evaluator: [{ evaluator: "ana", count: 1 }],
  active_assignments: 0,
};

function renderPage() {
  const fetchMock = mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(
        ["evaluation_engine.view_evaluation", "evaluation_engine.change_evaluation"],
        [moduleInfo("evaluation_engine")],
      ),
    }),
    [`GET ${B}/models/?limit=10&offset=0`]: () => page([]),
    [`GET ${B}/evaluations/?limit=10&offset=0`]: () =>
      page([{ id: 4, model: 2, name: "Autoevaluación 2026", period: "2026-2", status: "open" }]),
    [`GET ${B}/criteria/?model=2&limit=1000`]: () =>
      page([
        { id: 10, model: 2, parent: null, code: "F1", name: "Factor", weight: "100" },
        { id: 11, model: 2, parent: 10, code: "C1", name: "Misión", weight: "50" },
        { id: 12, model: 2, parent: 10, code: "C2", name: "Proyecto", weight: "50" },
      ]),
    [`GET ${B}/levels/?model=2&limit=1000`]: () =>
      page([
        { id: 1, model: 2, value: "1.00", label: "Bajo" },
        { id: 2, model: 2, value: "5.00", label: "Pleno" },
      ]),
    [`GET ${B}/scores/?evaluation=4&limit=1000`]: () =>
      page([
        {
          id: 7,
          evaluation: 4,
          criterion: 11,
          value: "5.00",
          applicable: true,
          narrative: "",
          evaluator: 1,
          updated_at: "2026-11-02T10:00:00Z",
        },
      ]),
    [`GET ${B}/evaluations/4/progress/`]: () => ({ body: progress }),
    [`POST ${B}/evaluations/4/score/`]: () => ({ body: {} }),
    [`GET ${B}/assignments/?evaluation=4&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/results/?evaluation=4&limit=10&offset=0`]: () =>
      page([
        {
          id: 1,
          sequence: 1,
          total: "4.00",
          band_label: "Alto",
          is_final: false,
          calculated_at: "2026-11-05T10:00:00Z",
        },
      ]),
  });
  render(
    <MemoryRouter>
      <AuthProvider>
        <AccessProvider>
          <EvaluationPage />
        </AccessProvider>
      </AuthProvider>
    </MemoryRouter>,
  );
  return fetchMock;
}

describe("EvaluationPage", () => {
  it("scores leaf criteria against the model's levels", async () => {
    const fetchMock = renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Abrir" }));

    expect(await screen.findByText(/1 de 2 criterios calificados/)).toBeVisible();
    expect(screen.getByText(/Faltan: C2/)).toBeVisible();
    expect(screen.queryByRole("cell", { name: "Factor" })).toBeNull(); // parents are not scored
    expect(screen.getByLabelText("Valor de C1 Misión")).toHaveValue("5.00");
    expect(await screen.findByText("Alto")).toBeVisible();

    await user.selectOptions(screen.getByLabelText("Valor de C2 Proyecto"), "1.00");
    await user.type(screen.getByLabelText("Juicio sobre C2 Proyecto"), "Débil");
    await user.click(screen.getByRole("button", { name: "Guardar C2 Proyecto" }));
    const call = fetchMock.mock.calls.find(([path]) => path === `${B}/evaluations/4/score/`);
    expect(call?.[1]?.body).toBe(
      JSON.stringify({ criterion: 12, value: "1.00", applicable: true, narrative: "Débil" }),
    );
  });
});
