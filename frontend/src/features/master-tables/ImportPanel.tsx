import {
  Button,
  FileUploader,
  FormGroup,
  RadioButton,
  RadioButtonGroup,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Notice, Section } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";

type Column = components["schemas"]["Column"];
type Preview = components["schemas"]["TableImportPreview"];
type Quality = components["schemas"]["Quality"];
type Mapping = Record<string, string | null>;
type Mode = "replace" | "append";

export const ACCEPTED = [".csv", ".txt", ".json", ".xlsx"];

function cellText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

/**
 * Fill a draft table from a CSV, TXT, JSON or XLSX file: preview with suggested column mapping
 * and the same checks as typed rows, adjust the mapping, then replace or append the rows.
 * Uploads are multipart, so this screen uses `apiRequest` with the generated types.
 */
export default function ImportPanel({
  snapshotId,
  columns,
  onImported,
}: {
  snapshotId: number;
  columns: Column[];
  onImported: (quality: Quality) => void;
}) {
  const { t } = useTranslation("masterTables");
  const format = useFormatters();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [mode, setMode] = useState<Mode>("replace");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const base = `/api/v1/master-tables/tables/${String(snapshotId)}/import/`;

  function form(chosen: File, map: Mapping | null) {
    const body = new FormData();
    body.append("file", chosen);
    if (map) body.append("mapping", JSON.stringify(map));
    body.append("mode", mode);
    return body;
  }

  async function check(chosen: File, map: Mapping | null) {
    setBusy(true);
    setError(null);
    try {
      const result = await apiRequest<Preview>(`${base}preview/`, {
        method: "POST",
        body: form(chosen, map),
      });
      setPreview(result);
      setMapping(result.mapping);
    } catch (caught) {
      setPreview(null);
      setError(caught instanceof ApiError ? caught.message : t("import.failed"));
    } finally {
      setBusy(false);
    }
  }

  async function apply() {
    if (!file || !mapping) return;
    setBusy(true);
    setError(null);
    try {
      const quality = await apiRequest<Quality>(base, {
        method: "POST",
        body: form(file, mapping),
      });
      setFile(null);
      setPreview(null);
      setMapping(null);
      onImported(quality);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("import.failed"));
    } finally {
      setBusy(false);
    }
  }

  const mapped = columns.filter((c) => mapping?.[c.code]);

  return (
    <Section title={t("import.title")} description={t("import.help")} level={3}>
      <FileUploader
        labelTitle={t("import.file")}
        labelDescription={t("import.formats")}
        buttonLabel={t("import.choose")}
        buttonKind="tertiary"
        accept={ACCEPTED}
        filenameStatus="edit"
        iconDescription={t("import.remove")}
        disabled={busy}
        onChange={(event) => {
          const input = event.target;
          const chosen = input instanceof HTMLInputElement ? (input.files?.[0] ?? null) : null;
          setFile(chosen);
          setPreview(null);
          setMapping(null);
          if (chosen) void check(chosen, null);
        }}
        onDelete={() => {
          setFile(null);
          setPreview(null);
          setMapping(null);
        }}
      />
      {error && <Notice kind="error">{error}</Notice>}
      {preview && mapping && file && (
        <>
          <p>
            {t("import.summary", {
              count: preview.total_rows,
              format: preview.format.toUpperCase(),
            })}
            {preview.problem_count > 0 &&
              ` ${t("import.problemSummary", { count: preview.problem_count })}`}
          </p>
          <FormGroup legendText={t("import.mapping")}>
            {columns.map((c) => (
              <Select
                key={c.code}
                id={`map-${c.code}`}
                size="sm"
                labelText={`${c.label}${c.required ? " *" : ""}`}
                value={mapping[c.code] ?? ""}
                disabled={busy}
                onChange={(event) => {
                  const next = { ...mapping, [c.code]: event.target.value || null };
                  setMapping(next);
                  void check(file, next);
                }}
              >
                <SelectItem value="" text={t("import.notImported")} />
                {preview.headers.map((h) => (
                  <SelectItem key={h} value={h} text={h} />
                ))}
              </Select>
            ))}
          </FormGroup>
          {preview.unmapped_headers.length > 0 && (
            <p className="cm-section__description">
              {t("import.ignored", { headers: preview.unmapped_headers.join(", ") })}
            </p>
          )}
          {mapped.length > 0 && preview.sample.length > 0 && (
            <TableContainer>
              <Table size="sm" aria-label={t("import.sample")}>
                <TableHead>
                  <TableRow>
                    <TableHeader>#</TableHeader>
                    {mapped.map((c) => (
                      <TableHeader key={c.code}>{c.label}</TableHeader>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {preview.sample.map((row, index) => (
                    <TableRow key={`sample-${String(index)}`}>
                      <TableCell>{index + 1}</TableCell>
                      {mapped.map((c) => (
                        <TableCell key={c.code}>{cellText(row[c.code])}</TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
          {preview.problems.slice(0, 10).map((p) => (
            <Notice key={p.row} kind="warning">
              {t("editor.rowProblem", { row: format.number(p.row) })}:{" "}
              {Object.entries(p.messages)
                .map(([code, message]) => {
                  const label = columns.find((c) => c.code === code)?.label;
                  return label ? `${label}: ${message}` : message;
                })
                .join(" ")}
            </Notice>
          ))}
          <RadioButtonGroup
            legendText={t("import.mode")}
            name={`import-mode-${String(snapshotId)}`}
            valueSelected={mode}
            onChange={(value) => setMode(value === "append" ? "append" : "replace")}
          >
            <RadioButton id="import-replace" value="replace" labelText={t("import.replace")} />
            <RadioButton id="import-append" value="append" labelText={t("import.append")} />
          </RadioButtonGroup>
          {preview.problem_count > 0 && <Notice kind="info">{t("import.problemsKept")}</Notice>}
          <div className="cm-row-actions">
            <Button
              size="md"
              disabled={busy || mapped.length === 0 || preview.total_rows === 0}
              onClick={() => void apply()}
            >
              {t("import.apply", { count: preview.total_rows })}
            </Button>
          </div>
        </>
      )}
    </Section>
  );
}
