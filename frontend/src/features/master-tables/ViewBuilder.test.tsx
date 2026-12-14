import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import ViewBuilder from "./ViewBuilder";

afterEach(() => {
  vi.unstubAllGlobals();
});

const view = {
  id: 4,
  definition: 2,
  definition_label: "matricula v1",
  definition_status: "published",
  source: null,
  name: "Estudiantes por periodo",
  spec: {},
  created_at: "2026-12-14T10:00:00Z",
  updated_at: "2026-12-14T10:00:00Z",
};
const definition = {
  id: 2,
  code: "matricula",
  version: 1,
  name: "Matrícula",
  responsible_unit: 1,
  responsible_unit_label: "FAC",
  status: "published",
  published_at: null,
  created_at: "2026-12-14T10:00:00Z",
  columns: [
    { id: 1, definition: 2, code: "program", label: "Programa", data_type: "text" },
    { id: 2, definition: 2, code: "enrolled", label: "Matriculados", data_type: "integer" },
  ],
};

const emptyResult = { columns: [], rows: [], truncated: false };

function bodyOf(init: RequestInit): unknown {
  return typeof init.body === "string" ? JSON.parse(init.body) : null;
}

describe("ViewBuilder", () => {
  it("builds a grouped total, previews it from the database and saves the spec", async () => {
    await i18n.changeLanguage("es");
    const bodies: unknown[] = [];
    const onSaved = vi.fn();
    mockApi({
      "GET /api/v1/master-tables/definitions/2/": () => ({ body: definition }),
      "GET /api/v1/master-tables/views/4/results/": () => ({ body: emptyResult }),
      "GET /api/v1/master-tables/charts/?view=4&is_active=true&limit=50": () => ({
        body: { count: 0, results: [] },
      }),
      "POST /api/v1/master-tables/views/preview/": (init) => {
        bodies.push(bodyOf(init));
        return {
          body: {
            columns: [
              { code: "period", label: "period", type: "text" },
              { code: "students", label: "Estudiantes", type: "number" },
            ],
            rows: [{ period: "2026-1", students: 12345 }],
            truncated: false,
          },
        };
      },
      "PATCH /api/v1/master-tables/views/4/": (init) => {
        bodies.push(bodyOf(init));
        return { body: view };
      },
    });
    render(<ViewBuilder view={view} onSaved={onSaved} />);

    const groups = await screen.findByRole("group", { name: "Agrupar filas por" });
    await userEvent.click(within(groups).getByLabelText("Periodo"));
    await userEvent.click(screen.getByRole("button", { name: "Agregar total" }));
    await userEvent.selectOptions(screen.getByLabelText("Función"), "sum");
    await userEvent.selectOptions(
      within(screen.getByRole("group", { name: "Totales" })).getByLabelText("Columna"),
      "enrolled",
    );
    const totals = screen.getByRole("group", { name: "Totales" });
    await userEvent.type(within(totals).getByLabelText("Nombre"), "Estudiantes");
    await userEvent.clear(within(totals).getByLabelText("Código"));
    await userEvent.type(within(totals).getByLabelText("Código"), "students");

    await userEvent.click(screen.getByRole("button", { name: "Vista previa" }));
    expect(await screen.findByRole("cell", { name: "12.345" })).toBeVisible();
    const expected = {
      group_by: ["period"],
      aggregates: [{ code: "students", fn: "sum", column: "enrolled", label: "Estudiantes" }],
    };
    expect(bodies[0]).toEqual({ definition: 2, spec: expected });

    await userEvent.click(screen.getByRole("button", { name: "Guardar vista" }));
    expect(await screen.findByText("Vista guardada.")).toBeVisible();
    expect(bodies[1]).toEqual({ spec: expected });
    expect(onSaved).toHaveBeenCalled();
  });

  it("shows why the database refused a view", async () => {
    await i18n.changeLanguage("es");
    mockApi({
      "GET /api/v1/master-tables/definitions/2/": () => ({ body: definition }),
      "GET /api/v1/master-tables/views/4/results/": () => ({ body: emptyResult }),
      "GET /api/v1/master-tables/charts/?view=4&is_active=true&limit=50": () => ({
        body: { count: 0, results: [] },
      }),
      "POST /api/v1/master-tables/views/preview/": () => ({
        status: 400,
        body: { spec: ["La suma y el promedio necesitan una columna numérica."] },
      }),
    });
    render(<ViewBuilder view={view} onSaved={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Vista previa" }));
    expect(
      await screen.findByText("La suma y el promedio necesitan una columna numérica."),
    ).toBeVisible();
  });
});
