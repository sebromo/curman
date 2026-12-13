import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockApi } from "@/test/mockApi";

import PublicSurveyPage from "./PublicSurveyPage";

afterEach(() => {
  vi.unstubAllGlobals();
});

const survey = {
  title: "Satisfacción estudiantil",
  introduction: "",
  privacy_notice: "Finalidad: mejorar el programa.",
  anonymous: true,
  questions: [
    {
      code: "q1",
      text: "¿Recomienda el programa?",
      hint: "",
      kind: "single_choice",
      is_required: true,
      section: null,
      min_value: null,
      max_value: null,
      max_length: null,
      show_if_question: null,
      show_if_values: [],
      options: [
        { id: 1, value: "si", label: "Sí", numeric_value: null, position: 0 },
        { id: 2, value: "no", label: "No", numeric_value: null, position: 1 },
      ],
    },
    {
      code: "q2",
      text: "¿Por qué no?",
      hint: "",
      kind: "text",
      is_required: true,
      section: null,
      min_value: null,
      max_value: null,
      max_length: 500,
      show_if_question: "q1",
      show_if_values: ["no"],
      options: [],
    },
  ],
};

describe("PublicSurveyPage", () => {
  it("shows conditional questions, checks required answers and submits", async () => {
    const posted: unknown[] = [];
    mockApi({
      "GET /api/v1/surveys/respond/tok123/": () => ({ body: survey }),
      "POST /api/v1/surveys/respond/tok123/": (init) => {
        posted.push(typeof init.body === "string" ? JSON.parse(init.body) : null);
        return { status: 204 };
      },
    });
    render(
      <MemoryRouter initialEntries={["/survey/tok123"]}>
        <Routes>
          <Route path="survey/:token" element={<PublicSurveyPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText("Finalidad: mejorar el programa.")).toBeVisible();
    expect(screen.getByText(/Sus respuestas son anónimas/)).toBeVisible();
    expect(screen.queryByText("¿Por qué no?")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Enviar respuestas" }));
    expect(await screen.findByText("Esta pregunta es obligatoria.")).toBeVisible();
    expect(posted).toHaveLength(0);

    await userEvent.click(screen.getByLabelText("No"));
    await userEvent.type(await screen.findByLabelText(/¿Por qué no\?/), "Horarios");
    await userEvent.click(screen.getByRole("button", { name: "Enviar respuestas" }));
    await waitFor(() => expect(posted).toEqual([{ answers: { q1: "no", q2: "Horarios" } }]));
    expect(await screen.findByText(/Sus respuestas fueron registradas/)).toBeVisible();
  });

  it("explains an invalid link", async () => {
    mockApi({
      "GET /api/v1/surveys/respond/bad/": () => ({
        status: 403,
        body: { detail: "El enlace no es válido o ya fue usado." },
      }),
    });
    render(
      <MemoryRouter initialEntries={["/survey/bad"]}>
        <Routes>
          <Route path="survey/:token" element={<PublicSurveyPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText("El enlace no es válido o ya fue usado.")).toBeVisible();
  });
});
