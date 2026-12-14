import "@carbon/charts-react/styles.css";

import { ChartTheme, LineChart, ScaleTypes } from "@carbon/charts-react";
import type { ChartTabularData } from "@carbon/charts-react";
import { useTranslation } from "react-i18next";

import { useFormatters } from "@/shared/i18n/format";

export interface TrendPoint {
  period: string;
  value: number;
  version: number;
}

export interface Reference {
  label: string;
  value: number;
}

/**
 * One series per definition version: values measured with different versions of an indicator's
 * definition are not directly comparable, so they are never joined by one line.
 */
export function toTrendData(
  points: TrendPoint[],
  seriesName: (version: number) => string,
): ChartTabularData {
  return points.map((p) => ({ group: seriesName(p.version), key: p.period, value: p.value }));
}

/**
 * An indicator over time with Carbon Charts: a line per definition version and labelled
 * reference lines (target, baseline). The toolbar offers the data as a table, and the panel
 * shows the same values in a table below. Lazy-loaded with the indicator trend.
 */
export default function TrendChart({
  points,
  references,
  unit,
}: {
  points: TrendPoint[];
  references: Reference[];
  unit: string;
}) {
  const { t, i18n } = useTranslation("indicators");
  const format = useFormatters();
  if (points.length === 0) return null;
  const data = toTrendData(points, (version) => t("trend.series", { version }));
  return (
    <LineChart
      data={data}
      options={{
        title: t("trend.chartTitle", { count: points.length }),
        height: "320px",
        theme: ChartTheme.G10,
        locale: {
          code: i18n.language,
          // Carbon Charts also passes labels through here; only format real numbers.
          number: (value: number) =>
            typeof value === "number" ? format.number(value) : String(value),
        },
        toolbar: { enabled: true },
        axes: {
          bottom: { mapsTo: "key", scaleType: ScaleTypes.LABELS },
          left: {
            mapsTo: "value",
            scaleType: ScaleTypes.LINEAR,
            title: unit,
            thresholds: references.map((r) => ({ value: r.value, label: r.label })),
          },
        },
      }}
    />
  );
}
