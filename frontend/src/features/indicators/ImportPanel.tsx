import {
  Button,
  FileUploader,
  RadioButton,
  RadioButtonGroup,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Notice, Section } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

import { INDICATORS } from "./api";

type Batch = components["schemas"]["Import"];
interface Option {
  id: number;
  code: string;
  name: string;
}

/** Upload → preview with per-row checks → apply all rows or none. */
export default function ImportPanel({ onApplied }: { onApplied: () => void }) {
  const { t } = useTranslation("indicators");
  const definitions = useApiData<{ results: Option[] }>(
    `${INDICATORS}/definitions/?status=published&is_current=true&limit=200`,
    t("errors.load"),
  );
  const [definition, setDefinition] = useState("");
  const [mode, setMode] = useState("create");
  const [file, setFile] = useState<File | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<Batch>) {
    setBusy(true);
    setError(null);
    try {
      setBatch(await action());
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.import"));
    } finally {
      setBusy(false);
    }
  }

  const upload = () =>
    run(() => {
      const form = new FormData();
      form.append("definition", definition);
      form.append("mode", mode);
      if (file) form.append("file", file);
      return apiRequest<Batch>(`${INDICATORS}/imports/upload/`, { method: "POST", body: form });
    });

  return (
    <Section title={t("import.title")} description={t("import.help")} level={2}>
      <Select
        id="import-definition"
        labelText={t("fields.definition")}
        value={definition}
        onChange={(e) => setDefinition(e.target.value)}
      >
        <SelectItem value="" text="" />
        {definitions.data?.results.map((d) => (
          <SelectItem key={d.id} value={String(d.id)} text={`${d.code} · ${d.name}`} />
        ))}
      </Select>
      <RadioButtonGroup
        legendText={t("import.mode")}
        name="import-mode"
        valueSelected={mode}
        onChange={(v) => setMode(String(v))}
      >
        <RadioButton id="mode-create" value="create" labelText={t("import.modeCreate")} />
        <RadioButton id="mode-revise" value="revise" labelText={t("import.modeRevise")} />
      </RadioButtonGroup>
      <FileUploader
        labelTitle={t("import.file")}
        labelDescription={t("import.columns")}
        buttonLabel={t("import.choose")}
        accept={[".csv"]}
        filenameStatus="edit"
        iconDescription={t("import.remove")}
        onChange={(event) => {
          const input = event.target;
          setFile(input instanceof HTMLInputElement ? (input.files?.[0] ?? null) : null);
        }}
        onDelete={() => setFile(null)}
      />
      <Button size="md" disabled={!definition || !file || busy} onClick={() => void upload()}>
        {t("import.preview")}
      </Button>
      {error && <Notice kind="error">{error}</Notice>}
      {batch && (
        <>
          <h3>{t("import.previewTitle", { file: batch.filename })}</h3>
          {batch.status === "applied" && <Notice kind="success">{t("import.applied")}</Notice>}
          <div className="cm-table-scroll">
            <Table size="sm">
              <caption>{t("import.rowsCaption")}</caption>
              <TableHead>
                <TableRow>
                  <TableHeader scope="col">{t("import.line")}</TableHeader>
                  <TableHeader scope="col">{t("columns.period")}</TableHeader>
                  <TableHeader scope="col">{t("columns.unit")}</TableHeader>
                  <TableHeader scope="col">{t("columns.value")}</TableHeader>
                  <TableHeader scope="col">{t("import.problems")}</TableHeader>
                </TableRow>
              </TableHead>
              <TableBody>
                {batch.rows.map((r) => (
                  <TableRow key={r.line} className={r.problems.length ? "cm-row-error" : ""}>
                    <TableHeader scope="row">{r.line}</TableHeader>
                    <TableCell>{r.period}</TableCell>
                    <TableCell>{r.unit_code}</TableCell>
                    <TableCell>{r.computed_value ?? "—"}</TableCell>
                    <TableCell>{r.problems.join(" ") || t("import.ok")}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {batch.status === "preview" && (
            <div className="cm-row-actions">
              <Button
                size="md"
                disabled={busy || batch.line_errors.length > 0}
                onClick={() =>
                  void run(() =>
                    apiRequest<Batch>(`${INDICATORS}/imports/${String(batch.id)}/apply/`, {
                      method: "POST",
                    }),
                  ).then(onApplied)
                }
              >
                {t("import.apply")}
              </Button>
              <Button
                kind="ghost"
                size="md"
                onClick={() =>
                  void run(() =>
                    apiRequest<Batch>(`${INDICATORS}/imports/${String(batch.id)}/discard/`, {
                      method: "POST",
                    }),
                  )
                }
              >
                {t("import.discard")}
              </Button>
            </div>
          )}
        </>
      )}
    </Section>
  );
}
