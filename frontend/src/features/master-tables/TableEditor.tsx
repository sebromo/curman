import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TextInput,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

import ImportPanel from "./ImportPanel";

type Snapshot = components["schemas"]["Snapshot"];
type Definition = components["schemas"]["Definition"];
type RowsOut = components["schemas"]["RowsOut"];
type Quality = components["schemas"]["Quality"];
type Cell = string;

const TABLES = "/api/v1/master-tables/tables/";

function asText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string" || typeof value === "number") return String(value);
  return JSON.stringify(value);
}

/** Spreadsheet-like editing of one period's table, with server-side checks per cell. */
export default function TableEditor({
  snapshot,
  onChanged,
}: {
  snapshot: Snapshot;
  onChanged: () => void;
}) {
  const { t } = useTranslation("masterTables");
  const { can } = useAccess();
  const format = useFormatters();
  const definition = useApiData<Definition>(
    `/api/v1/master-tables/definitions/${String(snapshot.definition)}/`,
    t("errors.load"),
  );
  const stored = useApiData<RowsOut>(`${TABLES}${String(snapshot.id)}/rows/`, t("errors.load"));
  const [rowsDraft, setRows] = useState<Record<string, Cell>[] | null>(null);
  const [savedQuality, setQuality] = useState<Quality | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [imported, setImported] = useState<number | null>(null);
  const editable = snapshot.status === "draft" && can("master_tables.change_mastertablesnapshot");

  if (definition.error || stored.error)
    return <Notice kind="error">{definition.error ?? stored.error}</Notice>;
  if (!definition.data || !stored.data) return <LoadingState />;
  const columns = definition.data.columns;
  const rows =
    rowsDraft ??
    stored.data.rows.map((r) =>
      Object.fromEntries(Object.entries(r).map(([k, v]) => [k, asText(v)])),
    );
  const quality = savedQuality ?? stored.data.quality;
  const problems = new Map(quality.problems.map((p) => [p.row, p.messages]));

  async function save() {
    setError(null);
    setSaved(false);
    setImported(null);
    try {
      const body = rows.map((r) =>
        Object.fromEntries(Object.entries(r).filter(([, v]) => v !== "")),
      );
      const result = await apiRequest<Quality>(`${TABLES}${String(snapshot.id)}/rows/`, {
        method: "PUT",
        body: { rows: body },
      });
      setQuality(result);
      setSaved(true);
      onChanged();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.save"));
    }
  }

  return (
    <Section
      title={t("editor.title", { name: snapshot.definition_label, period: snapshot.period })}
      level={2}
    >
      <p>
        {snapshot.unit_label}{" "}
        <StatusTag status={snapshot.status} label={t(`enums.snapshot.${snapshot.status}`)} />
        {quality.completeness !== null && (
          <> · {t("editor.completeness", { value: format.percent(quality.completeness) })}</>
        )}
        {` · ${t("editor.problems", { count: quality.problems.length })}`}
      </p>
      {snapshot.review_notes && (
        <Notice kind="warning" title={t("editor.reviewNotes")}>
          {snapshot.review_notes}
        </Notice>
      )}
      <TableContainer>
        <Table size="sm" aria-label={snapshot.definition_label}>
          <TableHead>
            <TableRow>
              <TableHeader>#</TableHeader>
              {columns.map((c) => (
                <TableHeader key={c.code}>
                  {c.label}
                  {c.required ? " *" : ""}
                </TableHeader>
              ))}
              {editable && <TableHeader>{t("editor.actions")}</TableHeader>}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((row, index) => {
              const rowProblems = problems.get(index + 1) ?? {};
              return (
                <TableRow key={`row-${String(index)}`}>
                  <TableCell>{index + 1}</TableCell>
                  {columns.map((c) => (
                    <TableCell key={c.code}>
                      {editable ? (
                        <TextInput
                          id={`cell-${String(index)}-${c.code}`}
                          labelText={t("editor.cell", { row: index + 1, column: c.label })}
                          hideLabel
                          size="sm"
                          value={row[c.code] ?? ""}
                          invalid={Boolean(rowProblems[c.code])}
                          invalidText={rowProblems[c.code]}
                          onChange={(event) => {
                            const next = [...rows];
                            next[index] = { ...row, [c.code]: event.target.value };
                            setRows(next);
                          }}
                        />
                      ) : (
                        row[c.code]
                      )}
                    </TableCell>
                  ))}
                  {editable && (
                    <TableCell>
                      <Button
                        kind="ghost"
                        size="sm"
                        onClick={() => setRows(rows.filter((_r, i) => i !== index))}
                      >
                        {t("editor.removeRow")}
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableContainer>
      {[...problems.entries()]
        .filter(([, messages]) => messages._key || messages._)
        .map(([row, messages]) => (
          <Notice key={row} kind="warning">
            {t("editor.rowProblem", { row })}: {messages._key ?? messages._}
          </Notice>
        ))}
      {error && <Notice kind="error">{error}</Notice>}
      {saved && <Notice kind="success">{t("editor.saved")}</Notice>}
      {imported !== null && <Notice kind="success">{t("import.done", { count: imported })}</Notice>}
      <div className="cm-row-actions">
        {editable && (
          <>
            <Button kind="tertiary" size="md" onClick={() => setRows([...rows, {}])}>
              {t("editor.addRow")}
            </Button>
            <Button size="md" onClick={() => void save()}>
              {t("editor.save")}
            </Button>
          </>
        )}
        <Button kind="ghost" size="md" href={`${TABLES}${String(snapshot.id)}/export/?as=xlsx`}>
          {t("actions.exportXlsx")}
        </Button>
        <Button kind="ghost" size="md" href={`${TABLES}${String(snapshot.id)}/export/`}>
          {t("actions.exportCsv")}
        </Button>
      </div>
      {editable && (
        <ImportPanel
          snapshotId={snapshot.id}
          columns={columns}
          onImported={(result) => {
            setRows(null);
            setQuality(result);
            setSaved(false);
            setImported(result.rows);
            stored.reload();
            onChanged();
          }}
        />
      )}
    </Section>
  );
}
