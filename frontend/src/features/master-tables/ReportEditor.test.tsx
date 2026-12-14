import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import ReportEditor from "./ReportEditor";

afterEach(() => {
  vi.unstubAllGlobals();
});

const result = {
  columns: [
    { code: "period", label: "Periodo", type: "text" },
    { code: "students", label: "Estudiantes", type: "number" },
  ],
  rows: [{ period: "2026-1", students: 50 }],
  truncated: false,
};
const report = {
  id: 2,
  title: "Informe de matrícula",
  description: "",
  blocks: [
    {
      id: 11,
      position: 1,
      kind: "text",
      heading: "Contexto",
      text: "La matrícula creció.",
      view: null,
      chart: null,
      result: null,
      error: "",
    },
    {
      id: 12,
      position: 2,
      kind: "table",
      heading: "Estudiantes por periodo",
      text: "",
      view: 4,
      chart: null,
      result,
      error: "",
    },
  ],
};

function routes(record: (key: string, body: unknown) => void) {
  const body = (init: RequestInit): unknown =>
    typeof init.body === "string" ? JSON.parse(init.body) : null;
  return {
    "GET /api/v1/master-tables/reports/2/render/": () => ({ body: report }),
    "GET /api/v1/master-tables/views/?is_active=true&limit=200": () => ({
      body: { count: 1, results: [{ id: 4, name: "Matrícula" }] },
    }),
    "GET /api/v1/master-tables/charts/?is_active=true&limit=200": () => ({
      body: { count: 0, results: [] },
    }),
    "POST /api/v1/master-tables/report-blocks/": (init: RequestInit) => {
      record("post", body(init));
      return { status: 201, body: { id: 13 } };
    },
    "PATCH /api/v1/master-tables/report-blocks/11/": (init: RequestInit) => {
      record("patch 11", body(init));
      return { body: { id: 11 } };
    },
    "PATCH /api/v1/master-tables/report-blocks/12/": (init: RequestInit) => {
      record("patch 12", body(init));
      return { body: { id: 12 } };
    },
  };
}

describe("ReportEditor", () => {
  it("shows text and view tables in order, with print and export", async () => {
    await i18n.changeLanguage("es");
    mockApi(routes(() => undefined));
    render(<ReportEditor reportId={2} canEdit={false} />);

    expect(await screen.findByText("La matrícula creció.")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Estudiantes por periodo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Imprimir o guardar como PDF" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Exportar XLSX" })).toHaveAttribute(
      "href",
      "/api/v1/master-tables/reports/2/export/?as=xlsx",
    );
    expect(screen.queryByText("Agregar un bloque")).toBeNull();
  });

  it("adds a table block after the last one", async () => {
    await i18n.changeLanguage("es");
    const calls: [string, unknown][] = [];
    mockApi(routes((key, body) => calls.push([key, body])));
    const user = userEvent.setup();
    render(<ReportEditor reportId={2} canEdit />);

    await user.selectOptions(await screen.findByLabelText("Tipo de bloque"), "table");
    await user.selectOptions(screen.getByLabelText("Vista que se muestra como tabla"), "4");
    await user.click(screen.getByRole("button", { name: "Agregar bloque" }));

    await vi.waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual([
      "post",
      { report: 2, position: 3, kind: "table", heading: "", view: 4 },
    ]);
  });

  it("moves a block by renumbering the positions that change", async () => {
    await i18n.changeLanguage("es");
    const calls: [string, unknown][] = [];
    mockApi(routes((key, body) => calls.push([key, body])));
    const user = userEvent.setup();
    render(<ReportEditor reportId={2} canEdit />);

    const [firstUp, secondUp] = await screen.findAllByRole("button", { name: "Subir" });
    expect(firstUp).toBeDisabled();
    if (!secondUp) throw new Error("second block has no move-up button");
    await user.click(secondUp);

    await vi.waitFor(() => expect(calls).toHaveLength(2));
    expect(calls).toEqual([
      ["patch 12", { position: 1 }],
      ["patch 11", { position: 2 }],
    ]);
  });
});
