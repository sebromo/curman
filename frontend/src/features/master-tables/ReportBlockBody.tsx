import { lazy, Suspense } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState, LoadingState, Notice } from "@/design-system";
import type { components } from "@/shared/api/schema";

import ViewResults from "./ViewResults";

// Carbon Charts (D3) only loads when a report has a chart.
const ViewChart = lazy(() => import("./ViewChart"));

type Block = components["schemas"]["RenderedBlock"];

/** One block of a live or issued report: its text, its view's table, or its chart. */
export default function ReportBlockBody({ block }: { block: Block }) {
  const { t } = useTranslation("masterTables");
  if (block.error) return <Notice kind="error">{block.error}</Notice>;
  if (block.kind === "text") return <p className="cm-report__text">{block.text}</p>;
  if (!block.result) return <EmptyState title={t("reports.missing")} />;
  if (block.kind === "chart" && block.chart) {
    return (
      <Suspense fallback={<LoadingState />}>
        <ViewChart chart={block.chart} result={block.result} />
      </Suspense>
    );
  }
  return <ViewResults result={block.result} label={block.heading || t("reports.table")} />;
}
