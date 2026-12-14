import { describe, expect, it } from "vitest";

import type { Chart } from "./ViewChart";
import { toChartData } from "./ViewChart";
import type { ViewResult } from "./ViewResults";

const result: ViewResult = {
  columns: [
    { code: "period", label: "Periodo", type: "text" },
    { code: "program", label: "Programa", type: "text" },
    { code: "students", label: "Estudiantes", type: "number" },
    { code: "approved", label: "Aprobados", type: "number" },
  ],
  rows: [
    { period: "2025-2", program: "Math", students: 40, approved: 30 },
    { period: "2026-1", program: "Math", students: 50, approved: null },
    { period: "2026-1", program: null, students: 5, approved: 2 },
  ],
  truncated: false,
};

const chart = (patch: Partial<Chart>): Chart => ({
  id: 1,
  view: 1,
  view_name: "v",
  title: "t",
  kind: "bar",
  category: "period",
  values: ["students"],
  series: "",
  created_at: "",
  ...patch,
});

describe("toChartData", () => {
  it("makes one series per plotted column and skips empty values", () => {
    expect(toChartData(chart({ values: ["students", "approved"] }), result, "—")).toEqual([
      { group: "Estudiantes", key: "2025-2", value: 40 },
      { group: "Aprobados", key: "2025-2", value: 30 },
      { group: "Estudiantes", key: "2026-1", value: 50 },
      { group: "Estudiantes", key: "2026-1", value: 5 },
      { group: "Aprobados", key: "2026-1", value: 2 },
    ]);
  });

  it("splits one column into series by another column", () => {
    expect(toChartData(chart({ series: "program" }), result, "—")).toEqual([
      { group: "Math", key: "2025-2", value: 40 },
      { group: "Math", key: "2026-1", value: 50 },
      { group: "—", key: "2026-1", value: 5 },
    ]);
  });

  it("makes pie slices from the category", () => {
    expect(toChartData(chart({ kind: "pie", category: "program" }), result, "—")).toEqual([
      { group: "Math", value: 40 },
      { group: "Math", value: 50 },
      { group: "—", value: 5 },
    ]);
  });
});
