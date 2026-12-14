import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/shared/i18n";
import { mockApi } from "@/test/mockApi";

import FeedsPanel from "./FeedsPanel";

afterEach(() => {
  vi.unstubAllGlobals();
});

const result = {
  columns: [
    { code: "period", label: "Periodo", type: "text" },
    { code: "unit_code", label: "Código de unidad", type: "text" },
    { code: "passed", label: "Aprobados", type: "number" },
    { code: "enrolled", label: "Matriculados", type: "number" },
  ],
  rows: [{ period: "2026-1", unit_code: "DEP", passed: 45, enrolled: 50 }],
  truncated: false,
};
const feed = {
  id: 7,
  view: 4,
  view_name: "Aprobación",
  indicator_code: "completion-rate",
  period_column: "period",
  unit_column: "unit_code",
  value_column: "",
  numerator_column: "passed",
  denominator_column: "enrolled",
  is_active: true,
  last_pushed_at: null,
  created_at: "2026-12-14T10:00:00Z",
};
const indicator = {
  id: 3,
  code: "completion-rate",
  name: "Tasa de aprobación",
  measurement_type: "percentage",
};

function routes(feeds: unknown[], onPost: (body: unknown) => void) {
  return {
    "GET /api/v1/master-tables/views/4/results/": () => ({ body: result }),
    "GET /api/v1/master-tables/feeds/?view=4&is_active=true&limit=50": () => ({
      body: { count: feeds.length, results: feeds },
    }),
    "GET /api/v1/indicators/definitions/?status=published&is_current=true&limit=200": () => ({
      body: { count: 1, results: [indicator] },
    }),
    "POST /api/v1/master-tables/feeds/": (init: RequestInit) => {
      onPost(typeof init.body === "string" ? JSON.parse(init.body) : null);
      return { status: 201, body: feed };
    },
    "POST /api/v1/master-tables/feeds/7/push/": () => ({
      body: { created: 1, revised: 2, unchanged: 3 },
    }),
  };
}

describe("FeedsPanel", () => {
  it("maps a percentage indicator to numerator and denominator columns", async () => {
    await i18n.changeLanguage("es");
    const posted: unknown[] = [];
    mockApi(routes([], (body) => posted.push(body)));
    const user = userEvent.setup();
    render(<FeedsPanel viewId={4} canEdit />);

    await user.selectOptions(
      await screen.findByLabelText("Indicador (versión publicada vigente)"),
      "completion-rate",
    );
    await user.selectOptions(screen.getByLabelText("Columna del numerador"), "passed");
    await user.selectOptions(screen.getByLabelText("Columna del denominador"), "enrolled");
    await user.click(screen.getByRole("button", { name: "Agregar" }));

    await vi.waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toMatchObject({
      view: 4,
      indicator_code: "completion-rate",
      period_column: "period",
      unit_column: "unit_code",
      numerator_column: "passed",
      denominator_column: "enrolled",
    });
  });

  it("pushes a feed and reports what the indicator recorded", async () => {
    await i18n.changeLanguage("es");
    mockApi(routes([feed], () => undefined));
    const user = userEvent.setup();
    render(<FeedsPanel viewId={4} canEdit />);

    await user.click(await screen.findByRole("button", { name: "Enviar al indicador" }));
    expect(
      await screen.findByText("Enviado: 1 observaciones nuevas, 2 revisiones, 3 sin cambios."),
    ).toBeInTheDocument();
  });

  it("only lists feeds to readers without permission to change them", async () => {
    await i18n.changeLanguage("es");
    mockApi(routes([feed], () => undefined));
    render(<FeedsPanel viewId={4} canEdit={false} />);
    expect(await screen.findByText(/completion-rate/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enviar al indicador" })).toBeNull();
    expect(screen.queryByText("Alimentar un indicador")).toBeNull();
  });
});
