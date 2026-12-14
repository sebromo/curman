import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import ReportEditor from "./ReportEditor";

afterEach(() => {
  vi.unstubAllGlobals();
});

const live = {
  id: 2,
  title: "Informe de matrícula",
  description: "",
  blocks: [
    {
      id: 11,
      position: 1,
      kind: "text",
      heading: "",
      text: "Texto vigente.",
      view: null,
      chart: null,
      result: null,
      error: "",
    },
  ],
};
const issued = {
  id: 5,
  report: 2,
  title: "Informe de matrícula",
  description: "",
  note: "CNA 2027",
  issued_by_username: "coord",
  issued_at: "2026-12-14T21:00:00Z",
  content: { ...live, blocks: [{ ...live.blocks[0], text: "Texto emitido." }] },
  sources: [
    {
      view: 4,
      name: "Matrícula",
      format: "matricula",
      format_name: "Matrícula",
      version: 1,
      spec: {},
      charts: [],
    },
  ],
};

describe("Issued reports", () => {
  it("issues a copy with a note and opens it, frozen", async () => {
    await i18n.changeLanguage("es");
    const posted: unknown[] = [];
    let list: unknown[] = [];
    mockApi({
      "GET /api/v1/master-tables/reports/2/render/": () => ({ body: live }),
      "GET /api/v1/master-tables/issued-reports/?report=2&limit=50": () => ({
        body: { count: list.length, results: list },
      }),
      "POST /api/v1/master-tables/reports/2/issue/": (init: RequestInit) => {
        posted.push(typeof init.body === "string" ? JSON.parse(init.body) : null);
        list = [issued];
        return { status: 201, body: issued };
      },
      "GET /api/v1/master-tables/issued-reports/5/": () => ({ body: issued }),
    });
    const user = userEvent.setup();
    render(<ReportEditor reportId={2} canEdit={false} canIssue />);

    expect(await screen.findByText("Este informe aún no se ha emitido.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Nota de la copia"), "CNA 2027");
    await user.click(screen.getByRole("button", { name: "Emitir una copia" }));

    expect(await screen.findByText("Texto emitido.")).toBeInTheDocument();
    expect(posted).toEqual([{ note: "CNA 2027" }]);
    expect(screen.getByText(/Esta copia no cambia/)).toBeInTheDocument();
    expect(screen.getByText("Matrícula: Matrícula, versión 1")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Exportar XLSX" })).toHaveAttribute(
      "href",
      "/api/v1/master-tables/issued-reports/5/export/?as=xlsx",
    );

    await user.click(screen.getByRole("button", { name: "Volver al informe vigente" }));
    expect(await screen.findByText("Texto vigente.")).toBeInTheDocument();
  });

  it("hides issuing without the permission", async () => {
    await i18n.changeLanguage("es");
    mockApi({
      "GET /api/v1/master-tables/reports/2/render/": () => ({ body: live }),
      "GET /api/v1/master-tables/issued-reports/?report=2&limit=50": () => ({
        body: { count: 1, results: [issued] },
      }),
    });
    render(<ReportEditor reportId={2} canEdit={false} />);
    expect(await screen.findByText(/CNA 2027/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Emitir una copia" })).toBeNull();
  });
});
