import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccessProvider } from "@/app/AccessContext";
import { AuthProvider } from "@/features/identity/AuthContext";
import { contextFor, mockApi, moduleInfo, sessionFor } from "@/test/mockApi";

import LearningOutcomesPage from "./LearningOutcomesPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const B = "/api/v1/learning-outcomes";
const page = (results: unknown[]) => ({ body: { count: results.length, results } });
const row = (period: string, result: string) => ({
  period,
  method: "Rúbrica",
  result,
  students_assessed: 20,
  students_achieved: 15,
  achievement_rate: 75,
});

function renderPage() {
  const q = "curriculum_version=3";
  return mockApi({
    "GET /api/v1/auth/session/": () => ({ body: sessionFor("es") }),
    "GET /api/v1/context/": () => ({
      body: contextFor(
        ["learning_outcomes.view_learningoutcome"],
        [moduleInfo("learning_outcomes")],
      ),
    }),
    "GET /api/v1/curriculum/versions/?limit=500": () =>
      page([{ id: 3, program: 1, label: "2026", status: "published", supersedes: null }]),
    [`GET ${B}/levels/?limit=10&offset=0`]: () => page([]),
    [`GET ${B}/outcomes/?${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/mappings/?raa__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/alignments/?outcome__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/assessments/?outcome__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/outcomes/coverage/?${q}`]: () => ({
      body: {
        matrix: { RAP1: { RAA1: "H" } },
        unmapped_raps: ["RAP2"],
        unmapped_raas: [],
        courses_without_raa: ["MAT101"],
        rap_support: { RAP1: 1, RAP2: 0 },
        single_support_raps: ["RAP1"],
        totals: { raps: 2, raas: 1, mappings: 1 },
      },
    }),
    [`GET ${B}/outcomes/achievement/?${q}`]: () => ({
      body: {
        outcomes: [
          {
            id: 1,
            code: "RAP1",
            kind: "rap",
            course: null,
            target: "4.00",
            history: [row("2026-1", "3.50")],
            latest: row("2026-1", "3.50"),
            met: false,
            indicative_from_raa: "3.80",
          },
        ],
        summary: {
          assessed: 1,
          not_assessed: ["RAP2"],
          below_target: ["RAP1"],
          without_target: [],
        },
      },
    }),
    [`GET ${B}/outcomes/traceability/?${q}`]: () => ({
      body: [
        {
          code: "RAP2",
          description: "Comunica resultados",
          alignments: [],
          latest: null,
          evidence: 0,
          supporting: [],
        },
      ],
    }),
  });
}

describe("LearningOutcomesPage", () => {
  it("shows coverage, achievement and traceability for the selected version", async () => {
    renderPage();
    render(
      <MemoryRouter>
        <AuthProvider>
          <AccessProvider>
            <LearningOutcomesPage />
          </AccessProvider>
        </AuthProvider>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Versión curricular"), "3");

    expect(await screen.findByText(/Esta versión no es un borrador/)).toBeVisible();
    expect(await screen.findByText("2 RAP, 1 RAA y 1 mapeos activos.")).toBeVisible();
    expect(screen.getByRole("cell", { name: "H" })).toBeVisible();
    expect(screen.getByText("MAT101", { exact: false })).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "Logro" }));
    expect(await screen.findByRole("cell", { name: "3.80" })).toBeVisible();
    expect(screen.getByText(/3.50 \(2026-1\)/)).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "Trazabilidad" }));
    expect(await screen.findByText("Ningún RAA soporta este RAP.")).toBeVisible();
  });
});
