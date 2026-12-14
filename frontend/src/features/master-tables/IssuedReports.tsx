import { Button, TextInput } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState, LoadingState, Notice, Section } from "@/design-system";
import { ApiError } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { api, unwrap } from "@/shared/api/typed";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

import ReportBlockBody from "./ReportBlockBody";

type Issued = components["schemas"]["IssuedReport"];
type IssuedItem = components["schemas"]["IssuedReportList"];

const ISSUED = "/api/v1/master-tables/issued-reports/";

/**
 * An issued copy: the report exactly as it was when issued, with the definitions behind its
 * numbers. It never changes, so it can stand as an accreditation record.
 */
export function IssuedReportView({ issuedId, onClose }: { issuedId: number; onClose: () => void }) {
  const { t } = useTranslation("masterTables");
  const format = useFormatters();
  const { data, error } = useApiData<Issued>(`${ISSUED}${String(issuedId)}/`, t("issued.failed"));
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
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
          <Button kind="ghost" size="md" href={`${ISSUED}${String(issuedId)}/export/?as=xlsx`}>
            {t("actions.exportXlsx")}
          </Button>
          <Button kind="ghost" size="md" onClick={onClose}>
            {t("issued.backToLive")}
          </Button>
        </div>
      }
    >
      <p className="cm-muted">
        {t("issued.stamp", {
          when: format.dateTime(data.issued_at),
          who: data.issued_by_username,
        })}
        {data.note && ` · ${data.note}`}
      </p>
      {data.content.blocks.map((block) => (
        <article key={block.id} className="cm-report__block">
          {block.heading && <h3>{block.heading}</h3>}
          <ReportBlockBody block={block} />
        </article>
      ))}
      <section className="cm-report__block" aria-label={t("issued.sources")}>
        <h3>{t("issued.sources")}</h3>
        <ul className="cm-history">
          {data.sources.map((source) => (
            <li key={source.view}>
              {t("issued.source", {
                view: source.name,
                format: source.format_name,
                version: source.version,
              })}
            </li>
          ))}
        </ul>
      </section>
    </Section>
  );
}

/** The issued copies of a report, and the step that issues a new one. */
export default function IssuedReports({
  reportId,
  canIssue,
  onOpen,
}: {
  reportId: number;
  canIssue: boolean;
  onOpen: (issuedId: number) => void;
}) {
  const { t } = useTranslation("masterTables");
  const format = useFormatters();
  const { data, error, reload } = useApiData<{ results: IssuedItem[] }>(
    `${ISSUED}?report=${String(reportId)}&limit=50`,
    t("issued.failed"),
  );
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [issueError, setIssueError] = useState<string | null>(null);

  async function issue() {
    setBusy(true);
    setIssueError(null);
    try {
      const issued = await unwrap(
        api.POST("/api/v1/master-tables/reports/{id}/issue/", {
          params: { path: { id: reportId } },
          body: { note },
        }),
      );
      setNote("");
      reload();
      onOpen(issued.id);
    } catch (caught) {
      setIssueError(caught instanceof ApiError ? caught.message : t("issued.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="cm-report__block cm-no-print">
      <h3>{t("issued.title")}</h3>
      <p className="cm-muted">{t("issued.help")}</p>
      {error && <Notice kind="error">{error}</Notice>}
      {!data && !error && <LoadingState />}
      {data?.results.length === 0 && <EmptyState title={t("issued.none")} />}
      {data?.results.map((item) => (
        <div key={item.id} className="cm-row-actions">
          <span>
            {format.dateTime(item.issued_at)} · {item.issued_by_username}
            {item.note && ` · ${item.note}`}
          </span>
          <Button kind="ghost" size="sm" onClick={() => onOpen(item.id)}>
            {t("actions.open")}
          </Button>
        </div>
      ))}
      {canIssue && (
        <div className="cm-row-actions">
          <TextInput
            id={`issue-note-${String(reportId)}`}
            size="sm"
            labelText={t("issued.note")}
            helperText={t("issued.noteHelp")}
            maxLength={300}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button size="md" disabled={busy} onClick={() => void issue()}>
            {t("issued.issue")}
          </Button>
        </div>
      )}
      {issueError && <Notice kind="error">{issueError}</Notice>}
    </div>
  );
}
