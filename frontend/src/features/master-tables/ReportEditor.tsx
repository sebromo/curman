import { Button, FormGroup, Select, SelectItem, TextArea, TextInput } from "@carbon/react";
import { lazy, Suspense, useState } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState, LoadingState, Notice, Section } from "@/design-system";
import { ApiError } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { api, unwrap } from "@/shared/api/typed";
import { useApiData } from "@/shared/api/useApiData";

import ViewResults from "./ViewResults";

// Carbon Charts (D3) only loads when a report has a chart.
const ViewChart = lazy(() => import("./ViewChart"));

type Rendered = components["schemas"]["RenderedReport"];
type Block = components["schemas"]["RenderedBlock"];
type Kind = components["schemas"]["ReportBlockKindEnum"];
type BlockRequest = components["schemas"]["ReportBlockRequest"];
type TableView = components["schemas"]["TableView"];
type TableChart = components["schemas"]["TableChart"];

const BASE = "/api/v1/master-tables/";
const KINDS: Kind[] = ["text", "table", "chart"];

function BlockBody({ block }: { block: Block }) {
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

function BlockForm({
  reportId,
  position,
  onCreated,
}: {
  reportId: number;
  position: number;
  onCreated: () => void;
}) {
  const { t } = useTranslation("masterTables");
  const views = useApiData<{ results: TableView[] }>(
    `${BASE}views/?is_active=true&limit=200`,
    t("reports.failed"),
  );
  const charts = useApiData<{ results: TableChart[] }>(
    `${BASE}charts/?is_active=true&limit=200`,
    t("reports.failed"),
  );
  const [kind, setKind] = useState<Kind>("text");
  const [heading, setHeading] = useState("");
  const [text, setText] = useState("");
  const [target, setTarget] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const id = (name: string) => `report-${String(reportId)}-block-${name}`;

  async function add() {
    const body: BlockRequest = { report: reportId, position, kind, heading };
    if (kind === "text") body.text = text;
    if (kind === "table") body.view = Number(target);
    if (kind === "chart") body.chart = Number(target);
    setBusy(true);
    setError(null);
    try {
      await unwrap(api.POST("/api/v1/master-tables/report-blocks/", { body }));
      setHeading("");
      setText("");
      setTarget("");
      onCreated();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("reports.failed"));
    } finally {
      setBusy(false);
    }
  }

  const ready = kind === "text" ? text.trim() !== "" : target !== "";
  return (
    <FormGroup legendText={t("reports.newBlock")} className="cm-no-print">
      <div className="cm-row-actions">
        <Select
          id={id("kind")}
          size="sm"
          labelText={t("reports.kind")}
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as Kind);
            setTarget("");
          }}
        >
          {KINDS.map((k) => (
            <SelectItem key={k} value={k} text={t(`reports.kinds.${k}`)} />
          ))}
        </Select>
        <TextInput
          id={id("heading")}
          size="sm"
          labelText={t("reports.heading")}
          value={heading}
          onChange={(e) => setHeading(e.target.value)}
        />
        {kind === "table" && (
          <Select
            id={id("view")}
            size="sm"
            labelText={t("reports.view")}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          >
            <SelectItem value="" text={t("feeds.choose")} />
            {(views.data?.results ?? []).map((v) => (
              <SelectItem key={v.id} value={String(v.id)} text={v.name} />
            ))}
          </Select>
        )}
        {kind === "chart" && (
          <Select
            id={id("chart")}
            size="sm"
            labelText={t("reports.chart")}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          >
            <SelectItem value="" text={t("feeds.choose")} />
            {(charts.data?.results ?? []).map((c) => (
              <SelectItem key={c.id} value={String(c.id)} text={`${c.title} (${c.view_name})`} />
            ))}
          </Select>
        )}
      </div>
      {kind === "text" && (
        <TextArea
          id={id("text")}
          labelText={t("reports.text")}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      )}
      {(views.error ?? charts.error) && <Notice kind="error">{views.error ?? charts.error}</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      <Button size="md" disabled={busy || !ready} onClick={() => void add()}>
        {t("reports.addBlock")}
      </Button>
    </FormGroup>
  );
}

/**
 * A report or dashboard: its blocks run their views for the reader each time it opens, so it
 * always matches the data and shows only rows in the reader's scope. Print gives the visual PDF;
 * XLSX gives each table or chart's data as a sheet.
 */
export default function ReportEditor({
  reportId,
  canEdit,
}: {
  reportId: number;
  canEdit: boolean;
}) {
  const { t } = useTranslation("masterTables");
  const { data, error, reload } = useApiData<Rendered>(
    `${BASE}reports/${String(reportId)}/render/`,
    t("reports.failed"),
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  const blocks = data.blocks;

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setActionError(null);
    try {
      await work();
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : t("reports.failed"));
    } finally {
      setBusy(false);
      reload();
    }
  }

  // Renumbers the blocks in their new order, saving only the positions that changed.
  const move = (index: number, step: -1 | 1) =>
    act(async () => {
      const order = [...blocks];
      const [moved] = order.splice(index, 1);
      if (!moved) return;
      order.splice(index + step, 0, moved);
      for (const [i, block] of order.entries()) {
        if (block.position === i + 1) continue;
        await unwrap(
          api.PATCH("/api/v1/master-tables/report-blocks/{id}/", {
            params: { path: { id: block.id } },
            body: { position: i + 1 },
          }),
        );
      }
    });

  const remove = (block: Block) =>
    act(() =>
      unwrap(
        api.DELETE("/api/v1/master-tables/report-blocks/{id}/", {
          params: { path: { id: block.id } },
        }),
      ),
    );

  const lastPosition = blocks.reduce((max, b) => Math.max(max, b.position), 0);
  return (
    <Section
      title={data.title}
      description={data.description}
      className="cm-report"
      actions={
        <div className="cm-row-actions cm-no-print">
          <Button kind="tertiary" size="md" onClick={() => window.print()}>
            {t("reports.print")}
          </Button>
          <Button
            kind="ghost"
            size="md"
            href={`${BASE}reports/${String(reportId)}/export/?as=xlsx`}
          >
            {t("actions.exportXlsx")}
          </Button>
        </div>
      }
    >
      {blocks.length === 0 && <EmptyState title={t("reports.empty")} />}
      {actionError && <Notice kind="error">{actionError}</Notice>}
      {blocks.map((block, index) => (
        <article key={block.id} className="cm-report__block">
          {block.heading && <h3>{block.heading}</h3>}
          <BlockBody block={block} />
          {canEdit && (
            <div className="cm-row-actions cm-no-print">
              <Button
                kind="ghost"
                size="sm"
                disabled={busy || index === 0}
                onClick={() => void move(index, -1)}
              >
                {t("reports.up")}
              </Button>
              <Button
                kind="ghost"
                size="sm"
                disabled={busy || index === blocks.length - 1}
                onClick={() => void move(index, 1)}
              >
                {t("reports.down")}
              </Button>
              <Button
                kind="danger--ghost"
                size="sm"
                disabled={busy}
                onClick={() => void remove(block)}
              >
                {t("reports.remove")}
              </Button>
            </div>
          )}
        </article>
      ))}
      {canEdit && <BlockForm reportId={reportId} position={lastPosition + 1} onCreated={reload} />}
    </Section>
  );
}
