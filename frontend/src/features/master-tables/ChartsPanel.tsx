import { Button, Checkbox, FormGroup, Select, SelectItem, TextInput } from "@carbon/react";
import { lazy, Suspense, useState } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState, LoadingState, Notice, Section } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

import type { ViewResult } from "./ViewResults";

// Carbon Charts (D3) only loads when a chart is shown.
const ViewChart = lazy(() => import("./ViewChart"));

type Chart = components["schemas"]["TableChart"];
type Kind = components["schemas"]["TableChartKindEnum"];
type ChartRequest = components["schemas"]["TableChartRequest"];
const KINDS: Kind[] = [
  "bar",
  "grouped_bar",
  "stacked_bar",
  "line",
  "area",
  "donut",
  "pie",
  "scatter",
];
const CHARTS = "/api/v1/master-tables/charts/";

const isKind = (value: string): value is Kind => (KINDS as string[]).includes(value);

function ChartForm({
  viewId,
  result,
  onCreated,
}: {
  viewId: number;
  result: ViewResult;
  onCreated: () => void;
}) {
  const { t } = useTranslation("masterTables");
  const numeric = result.columns.filter((c) => c.type === "number");
  const [draft, setDraft] = useState<ChartRequest>({
    view: viewId,
    title: "",
    kind: "bar",
    category: result.columns[0]?.code ?? "",
    values: numeric[0] ? [numeric[0].code] : [],
    series: "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<ChartRequest>) => setDraft({ ...draft, ...patch });

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await apiRequest(CHARTS, { method: "POST", body: draft });
      setDraft({ ...draft, title: "" });
      onCreated();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("charts.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormGroup legendText={t("charts.new")}>
      <div className="cm-row-actions">
        <TextInput
          id={`chart-title-${String(viewId)}`}
          size="sm"
          labelText={t("charts.title")}
          value={draft.title}
          onChange={(e) => set({ title: e.target.value })}
        />
        <Select
          id={`chart-kind-${String(viewId)}`}
          size="sm"
          labelText={t("charts.kind")}
          value={draft.kind}
          onChange={(e) => {
            if (isKind(e.target.value)) set({ kind: e.target.value });
          }}
        >
          {KINDS.map((k) => (
            <SelectItem key={k} value={k} text={t(`charts.kinds.${k}`)} />
          ))}
        </Select>
        <Select
          id={`chart-category-${String(viewId)}`}
          size="sm"
          labelText={t("charts.category")}
          value={draft.category}
          onChange={(e) => set({ category: e.target.value })}
        >
          {result.columns.map((c) => (
            <SelectItem key={c.code} value={c.code} text={c.label} />
          ))}
        </Select>
        <Select
          id={`chart-series-${String(viewId)}`}
          size="sm"
          labelText={t("charts.series")}
          value={draft.series ?? ""}
          onChange={(e) => set({ series: e.target.value })}
        >
          <SelectItem value="" text={t("views.none")} />
          {result.columns.map((c) => (
            <SelectItem key={c.code} value={c.code} text={c.label} />
          ))}
        </Select>
      </div>
      <FormGroup legendText={t("charts.values")}>
        {numeric.map((c) => (
          <Checkbox
            key={c.code}
            id={`chart-value-${String(viewId)}-${c.code}`}
            labelText={c.label}
            checked={draft.values.includes(c.code)}
            onChange={(_e, { checked }) =>
              set({
                values: checked
                  ? [...draft.values, c.code]
                  : draft.values.filter((v) => v !== c.code),
              })
            }
          />
        ))}
      </FormGroup>
      {error && <Notice kind="error">{error}</Notice>}
      <Button
        size="md"
        disabled={busy || !draft.title.trim() || draft.values.length === 0}
        onClick={() => void create()}
      >
        {t("charts.add")}
      </Button>
    </FormGroup>
  );
}

/** The charts of a view, drawn from its current result, and a form to add one. */
export default function ChartsPanel({ viewId, canEdit }: { viewId: number; canEdit: boolean }) {
  const { t } = useTranslation("masterTables");
  const result = useApiData<ViewResult>(
    `/api/v1/master-tables/views/${String(viewId)}/results/`,
    t("views.failed"),
  );
  const charts = useApiData<{ results: Chart[] }>(
    `${CHARTS}?view=${String(viewId)}&is_active=true&limit=50`,
    t("charts.failed"),
  );
  const [error, setError] = useState<string | null>(null);

  if (result.error || charts.error)
    return <Notice kind="error">{result.error ?? charts.error}</Notice>;
  if (!result.data || !charts.data) return <LoadingState />;
  const data = result.data;

  async function hide(chart: Chart) {
    setError(null);
    try {
      await apiRequest(`${CHARTS}${String(chart.id)}/`, {
        method: "PATCH",
        body: { is_active: false },
      });
      charts.reload();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("charts.failed"));
    }
  }

  return (
    <Section title={t("charts.sectionTitle")} description={t("charts.help")} level={3}>
      {charts.data.results.length === 0 && <EmptyState title={t("charts.none")} />}
      {error && <Notice kind="error">{error}</Notice>}
      {charts.data.results.map((chart) => (
        <div key={chart.id} className="cm-section">
          <Suspense fallback={<LoadingState />}>
            <ViewChart chart={chart} result={data} />
          </Suspense>
          {canEdit && (
            <Button kind="ghost" size="sm" onClick={() => void hide(chart)}>
              {t("charts.hide")}
            </Button>
          )}
        </div>
      ))}
      {canEdit && data.columns.length > 0 && (
        <ChartForm viewId={viewId} result={data} onCreated={charts.reload} />
      )}
    </Section>
  );
}
