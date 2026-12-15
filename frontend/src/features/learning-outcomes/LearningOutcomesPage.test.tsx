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
    [`GET ${B}/assessment-methods/?limit=10&offset=0`]: () => page([]),
    [`GET ${B}/mastery-scales/?limit=10&offset=0`]: () => page([]),
    [`GET ${B}/mastery-levels/?limit=10&offset=0`]: () => page([]),
    "GET /api/v1/curriculum/courses/?version=3&limit=500": () =>
      page([{ id: 7, version: 3, code: "MAT101", name: "Cálculo" }]),
    [`GET ${B}/units/?course=7&limit=10&offset=0`]: () =>
      page([{ id: 1, course: 7, code: "U1", name: "Límites", position: 0, outcomes: [4, 5] }]),
    [`GET ${B}/performance-indicators/?unit__course=7&limit=10&offset=0`]: () =>
      page([
        {
          id: 2,
          unit: 1,
          unit_code: "U1",
          code: "1.1",
          statement: "Calcula límites",
          contents: [9],
        },
      ]),
    [`GET ${B}/content/?course=7&limit=10&offset=0`]: () =>
      page([
        { id: 9, course: 7, title: "Definición de límite", dimension: "knowledge", position: 0 },
      ]),
    [`GET ${B}/instruments/?course=7&limit=10&offset=0`]: () =>
      page([
        {
          id: 11,
          course: 7,
          name: "Rúbrica del taller",
          instrument_type: "rubric",
          method: null,
          scale: 1,
        },
      ]),
    [`GET ${B}/criteria/?instrument__course=7&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/descriptors/?criterion__instrument__course=7&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/instruments/?course=7&limit=200`]: () =>
      page([
        {
          id: 11,
          course: 7,
          name: "Rúbrica del taller",
          instrument_type: "rubric",
          method: null,
          scale: 1,
        },
      ]),
    [`GET ${B}/criteria/?instrument__course=7&limit=500`]: () =>
      page([{ id: 21, instrument: 11, statement: "Exactitud", position: 0, indicators: [2] }]),
    [`GET ${B}/descriptors/?criterion__instrument__course=7&limit=1000`]: () =>
      page([{ id: 31, criterion: 21, level: 41, description: "Resultados correctos" }]),
    [`GET ${B}/mastery-levels/?limit=500`]: () =>
      page([
        { id: 40, scale: 1, name: "Básico", order: 1 },
        { id: 41, scale: 1, name: "Competente", order: 2 },
      ]),
    [`GET ${B}/outcomes/?${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/mappings/?course_outcome__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/alignments/?outcome__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/assessments/?outcome__${q}&limit=10&offset=0`]: () => page([]),
    [`GET ${B}/outcomes/coverage/?${q}`]: () => ({
      body: {
        matrix: { PO1: { CO1: "H" } },
        unmapped_program_outcomes: ["PO2"],
        unmapped_course_outcomes: [],
        courses_without_outcomes: ["MAT101"],
        program_outcome_support: { PO1: 1, PO2: 0 },
        single_support_program_outcomes: ["PO1"],
        course_outcomes_without_units: [],
        units_without_indicators: ["MAT101 · U2"],
        indicators_without_content: [],
        indicators_without_criteria: [],
        totals: {
          program_outcomes: 2,
          course_outcomes: 1,
          mappings: 1,
          units: 2,
          indicators: 3,
          contents: 4,
        },
      },
    }),
    [`GET ${B}/outcomes/achievement/?${q}`]: () => ({
      body: {
        outcomes: [
          {
            id: 1,
            code: "PO1",
            scope: "program",
            course: null,
            target: "4.00",
            history: [row("2026-1", "3.50")],
            latest: row("2026-1", "3.50"),
            met: false,
            indicative_from_courses: "3.80",
          },
        ],
        summary: {
          assessed: 1,
          not_assessed: ["PO2"],
          below_target: ["PO1"],
          without_target: [],
        },
      },
    }),
    [`GET ${B}/outcomes/traceability/?${q}`]: () => ({
      body: [
        {
          code: "PO2",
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
    expect(
      await screen.findByText(
        /2 resultados del programa, 1 resultados de cursos y 1 contribuciones/,
      ),
    ).toBeVisible();
    expect(screen.getByRole("cell", { name: "H" })).toBeVisible();
    expect(screen.getByText("MAT101 · U2", { exact: false })).toBeVisible();
    expect(screen.queryByText(/RAP|RAA/)).toBeNull();

    await user.click(screen.getByRole("tab", { name: "Logro" }));
    expect(await screen.findByRole("cell", { name: "3.80" })).toBeVisible();
    expect(screen.getByText(/3.50 \(2026-1\)/)).toBeVisible();

    await user.click(screen.getByRole("tab", { name: "Trazabilidad" }));
    expect(
      await screen.findByText(
        "Ningún resultado de curso contribuye a este resultado del programa.",
      ),
    ).toBeVisible();
  });

  it("shows a course's units, indicators, content and rubric", async () => {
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
    await user.selectOptions(await screen.findByLabelText("Curso"), "7");

    expect(await screen.findByText("Límites")).toBeVisible();
    expect(await screen.findByText("Calcula límites")).toBeVisible();
    expect(await screen.findByText("Conocimientos")).toBeVisible();
    const rubric = await screen.findByRole("table", { name: "Rúbrica del taller" });
    expect(rubric).toHaveTextContent("Competente");
    expect(rubric).toHaveTextContent("Resultados correctos");
    // The version is published: the design is read-only.
    expect(screen.queryByRole("button", { name: "Eliminar" })).toBeNull();
  });
});
