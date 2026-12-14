import { Button, FormGroup, Select, SelectItem } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState, LoadingState, Notice, Section } from "@/design-system";
import { ApiError } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { api, unwrap } from "@/shared/api/typed";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

import type { ViewResult } from "./ViewResults";

type Feed = components["schemas"]["TableIndicatorFeed"];
type FeedRequest = components["schemas"]["TableIndicatorFeedRequest"];
type PushResult = components["schemas"]["FeedPushResult"];
type Indicator = components["schemas"]["IndicatorDefinition"];

const FEEDS = "/api/v1/master-tables/feeds/";
const INDICATORS = "/api/v1/indicators/definitions/?status=published&is_current=true&limit=200";
// Measurement types recorded as numerator and denominator (the indicator computes the value).
const COMPONENTS = new Set(["percentage", "rate", "ratio"]);

function ColumnSelect({
  id,
  label,
  value,
  columns,
  optional = false,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  columns: ViewResult["columns"];
  optional?: boolean;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation("masterTables");
  return (
    <Select
      id={id}
      size="sm"
      labelText={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <SelectItem value="" text={optional ? t("views.none") : t("feeds.choose")} />
      {columns.map((c) => (
        <SelectItem key={c.code} value={c.code} text={c.label} />
      ))}
    </Select>
  );
}

function FeedForm({
  viewId,
  result,
  indicators,
  onCreated,
}: {
  viewId: number;
  result: ViewResult;
  indicators: Indicator[];
  onCreated: () => void;
}) {
  const { t } = useTranslation("masterTables");
  const has = (code: string) => result.columns.some((c) => c.code === code);
  const empty: FeedRequest = {
    view: viewId,
    indicator_code: "",
    period_column: has("period") ? "period" : "",
    unit_column: has("unit_code") ? "unit_code" : "",
    value_column: "",
    numerator_column: "",
    denominator_column: "",
  };
  const [draft, setDraft] = useState<FeedRequest>(empty);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<FeedRequest>) => setDraft({ ...draft, ...patch });
  const indicator = indicators.find((i) => i.code === draft.indicator_code);
  const components = indicator !== undefined && COMPONENTS.has(indicator.measurement_type);
  const numbers = result.columns.filter((c) => c.type === "number");
  const valueColumns = indicator?.measurement_type === "qualitative" ? result.columns : numbers;
  const id = (name: string) => `feed-${name}-${String(viewId)}`;

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await unwrap(api.POST("/api/v1/master-tables/feeds/", { body: draft }));
      setDraft(empty);
      onCreated();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("feeds.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormGroup legendText={t("feeds.new")}>
      <div className="cm-row-actions">
        <Select
          id={id("indicator")}
          size="sm"
          labelText={t("feeds.indicator")}
          value={draft.indicator_code}
          onChange={(e) => set({ indicator_code: e.target.value })}
        >
          <SelectItem value="" text={t("feeds.choose")} />
          {indicators.map((i) => (
            <SelectItem key={i.code} value={i.code} text={`${i.code} — ${i.name}`} />
          ))}
        </Select>
        <ColumnSelect
          id={id("period")}
          label={t("feeds.period")}
          value={draft.period_column ?? ""}
          columns={result.columns}
          onChange={(value) => set({ period_column: value })}
        />
        <ColumnSelect
          id={id("unit")}
          label={t("feeds.unit")}
          value={draft.unit_column ?? ""}
          columns={result.columns}
          optional
          onChange={(value) => set({ unit_column: value })}
        />
        {components ? (
          <>
            <ColumnSelect
              id={id("numerator")}
              label={t("feeds.numerator")}
              value={draft.numerator_column ?? ""}
              columns={numbers}
              onChange={(value) => set({ numerator_column: value })}
            />
            <ColumnSelect
              id={id("denominator")}
              label={t("feeds.denominator")}
              value={draft.denominator_column ?? ""}
              columns={numbers}
              onChange={(value) => set({ denominator_column: value })}
            />
          </>
        ) : (
          <ColumnSelect
            id={id("value")}
            label={t("feeds.value")}
            value={draft.value_column ?? ""}
            columns={valueColumns}
            onChange={(value) => set({ value_column: value })}
          />
        )}
      </div>
      {error && <Notice kind="error">{error}</Notice>}
      <Button
        size="md"
        disabled={busy || !draft.indicator_code || !draft.period_column}
        onClick={() => void create()}
      >
        {t("feeds.add")}
      </Button>
    </FormGroup>
  );
}

/**
 * Indicators fed by a view. Pushing sends each result row to the indicator as the observation of
 * its period (and unit); the indicators module records it, or adds a revision if it changed.
 */
export default function FeedsPanel({ viewId, canEdit }: { viewId: number; canEdit: boolean }) {
  const { t } = useTranslation("masterTables");
  const format = useFormatters();
  const result = useApiData<ViewResult>(
    `/api/v1/master-tables/views/${String(viewId)}/results/`,
    t("views.failed"),
  );
  const feeds = useApiData<{ results: Feed[] }>(
    `${FEEDS}?view=${String(viewId)}&is_active=true&limit=50`,
    t("feeds.failed"),
  );
  const indicators = useApiData<{ results: Indicator[] }>(INDICATORS, t("feeds.failed"));
  const [message, setMessage] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  if (result.error || feeds.error)
    return <Notice kind="error">{result.error ?? feeds.error}</Notice>;
  if (!result.data || !feeds.data) return <LoadingState />;
  const data = result.data;

  async function push(feed: Feed) {
    setBusy(feed.id);
    setMessage(null);
    try {
      const counts: PushResult = await unwrap(
        api.POST("/api/v1/master-tables/feeds/{id}/push/", { params: { path: { id: feed.id } } }),
      );
      setMessage({ kind: "success", text: t("feeds.pushed", counts) });
      feeds.reload();
    } catch (caught) {
      setMessage({
        kind: "error",
        text: caught instanceof ApiError ? caught.message : t("feeds.failed"),
      });
    } finally {
      setBusy(null);
    }
  }

  return (
    <Section title={t("feeds.sectionTitle")} description={t("feeds.help")} level={3}>
      {feeds.data.results.length === 0 && <EmptyState title={t("feeds.none")} />}
      {message && <Notice kind={message.kind}>{message.text}</Notice>}
      {feeds.data.results.map((feed) => (
        <div key={feed.id} className="cm-row-actions">
          <span>
            {feed.indicator_code} ·{" "}
            {feed.last_pushed_at
              ? t("feeds.lastPushed", { when: format.dateTime(feed.last_pushed_at) })
              : t("feeds.neverPushed")}
          </span>
          {canEdit && (
            <Button
              kind="tertiary"
              size="sm"
              disabled={busy !== null}
              onClick={() => void push(feed)}
            >
              {t("feeds.push")}
            </Button>
          )}
        </div>
      ))}
      {canEdit && data.columns.length > 0 && indicators.data && (
        <FeedForm
          viewId={viewId}
          result={data}
          indicators={indicators.data.results}
          onCreated={feeds.reload}
        />
      )}
    </Section>
  );
}
