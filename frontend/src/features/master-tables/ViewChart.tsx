import "@carbon/charts-react/styles.css";

import {
  AreaChart,
  ChartTheme,
  DonutChart,
  GroupedBarChart,
  LineChart,
  PieChart,
  ScaleTypes,
  ScatterChart,
  SimpleBarChart,
  StackedBarChart,
} from "@carbon/charts-react";
import type { ChartTabularData } from "@carbon/charts-react";
import { useTranslation } from "react-i18next";

import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";

import type { ViewResult } from "./ViewResults";

export type Chart = Pick<
  components["schemas"]["TableChart"],
  "title" | "kind" | "category" | "values" | "series"
>;

type Datum = ChartTabularData[number];

function label(value: unknown, empty: string): string {
  if (value === null || value === undefined || value === "") return empty;
  return typeof value === "string" || typeof value === "number" || typeof value === "boolean"
    ? String(value)
    : JSON.stringify(value);
}

/** Rows of a view's result in Carbon Charts' tabular shape: one datum per point. */
export function toChartData(chart: Chart, result: ViewResult, empty: string): ChartTabularData {
  const title = (code: string) => result.columns.find((c) => c.code === code)?.label ?? code;
  const data: Datum[] = [];
  for (const row of result.rows) {
    const key = label(row[chart.category], empty);
    if (chart.kind === "pie" || chart.kind === "donut") {
      const value = row[chart.values[0] ?? ""];
      if (typeof value === "number") data.push({ group: key, value });
      continue;
    }
    if (chart.series) {
      const value = row[chart.values[0] ?? ""];
      if (typeof value === "number") {
        data.push({ group: label(row[chart.series], empty), key, value });
      }
      continue;
    }
    for (const code of chart.values) {
      const value = row[code];
      if (typeof value === "number") data.push({ group: title(code), key, value });
    }
  }
  return data;
}

/**
 * Draws a saved chart of a dataset view with Carbon Charts, in the Carbon theme the app uses
 * and with numbers formatted for the reader's language. Carbon Charts' toolbar offers the data
 * as a table, the accessible alternative. Lazy-loaded: the library only loads on chart screens.
 */
export default function ViewChart({ chart, result }: { chart: Chart; result: ViewResult }) {
  const { t, i18n } = useTranslation("masterTables");
  const format = useFormatters();
  const data = toChartData(chart, result, t("charts.empty"));
  const category = result.columns.find((c) => c.code === chart.category);
  const numericCategory = category?.type === "number";
  const valueTitle = (code: string) => result.columns.find((c) => c.code === code)?.label ?? code;
  const base = {
    title: chart.title,
    height: "360px",
    theme: ChartTheme.G10,
    locale: {
      code: i18n.language,
      // Carbon Charts also passes labels through here; only format real numbers.
      number: (value: number) => (typeof value === "number" ? format.number(value) : String(value)),
    },
    toolbar: { enabled: true },
  };
  const axes = {
    bottom: {
      mapsTo: "key",
      scaleType: numericCategory ? ScaleTypes.LINEAR : ScaleTypes.LABELS,
      title: category?.label,
    },
    left: {
      mapsTo: "value",
      scaleType: ScaleTypes.LINEAR,
      title: chart.values.length === 1 ? valueTitle(chart.values[0] ?? "") : undefined,
    },
  };

  switch (chart.kind) {
    case "pie":
      return <PieChart data={data} options={base} />;
    case "donut":
      return <DonutChart data={data} options={base} />;
    case "line":
      return <LineChart data={data} options={{ ...base, axes }} />;
    case "area":
      return <AreaChart data={data} options={{ ...base, axes }} />;
    case "scatter":
      return <ScatterChart data={data} options={{ ...base, axes }} />;
    case "bar":
      // Several series side by side need grouped bars.
      return chart.series || chart.values.length > 1 ? (
        <GroupedBarChart data={data} options={{ ...base, axes }} />
      ) : (
        <SimpleBarChart data={data} options={{ ...base, axes }} />
      );
    case "grouped_bar":
      return <GroupedBarChart data={data} options={{ ...base, axes }} />;
    case "stacked_bar":
      return <StackedBarChart data={data} options={{ ...base, axes }} />;
    default:
      return <SimpleBarChart data={data} options={{ ...base, axes }} />;
  }
}
