import {
  Button,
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

import { EmptyState, KpiTile, LoadingState, Notice, Section } from "@/design-system";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Results = components["schemas"]["SurveyResults"];
type Question = components["schemas"]["ResultQuestion"];

const VERSIONS = "/api/v1/surveys/versions/";

function Distribution({ question }: { question: Question }) {
  const { t } = useTranslation("surveys");
  const format = useFormatters();
  const total = (question.options ?? []).reduce((sum, o) => sum + o.count, 0);
  return (
    <TableContainer>
      <Table size="sm" aria-label={question.text}>
        <TableHead>
          <TableRow>
            <TableHeader>{t("results.option")}</TableHeader>
            <TableHeader>{t("results.count")}</TableHeader>
            <TableHeader>{t("results.share")}</TableHeader>
          </TableRow>
        </TableHead>
        <TableBody>
          {(question.options ?? []).map((o) => (
            <TableRow key={o.value}>
              <TableCell>{o.option_label}</TableCell>
              <TableCell>{format.number(o.count)}</TableCell>
              <TableCell>
                <span className="cm-bar" aria-hidden="true">
                  <span style={{ width: `${String(total ? (100 * o.count) / total : 0)}%` }} />
                </span>{" "}
                {total ? format.percent((100 * o.count) / total) : "—"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

export default function SurveyResults({ versionId }: { versionId: number }) {
  const { t } = useTranslation("surveys");
  const format = useFormatters();
  const [group, setGroup] = useState("");
  const query = group ? `?group=${encodeURIComponent(group)}` : "";
  const { data, error, loading } = useApiData<Results>(
    `${VERSIONS}${String(versionId)}/results/${query}`,
    t("errors.results"),
  );

  if (error) return <Notice kind="error">{error}</Notice>;
  if (loading && !data) return <LoadingState />;
  if (!data) return null;

  return (
    <Section title={t("results.title")} level={2}>
      <section className="cm-kpi-grid" aria-label={t("results.summary")}>
        <KpiTile label={t("results.responses")} value={format.number(data.responses)} />
        <KpiTile label={t("results.invited")} value={format.number(data.invited)} />
        <KpiTile
          label={t("results.rate")}
          value={data.response_rate === null ? "—" : format.percent(data.response_rate)}
        />
      </section>
      {data.groups.length > 1 && (
        <Select
          id="results-group"
          labelText={t("results.group")}
          value={group}
          onChange={(event) => setGroup(event.target.value)}
        >
          <SelectItem value="" text={t("results.allGroups")} />
          {data.groups
            .filter((g) => !g.suppressed)
            .map((g) => (
              <SelectItem key={g.group} value={g.group} text={g.group || t("results.noGroup")} />
            ))}
        </Select>
      )}
      {data.suppressed && (
        <Notice kind="info">{t("results.suppressed", { count: data.min_group_size })}</Notice>
      )}
      {data.questions.map((q) => (
        <article key={q.code} className="cm-result">
          <h3>
            {q.code}. {q.text}
          </h3>
          <p className="cm-help">{t("results.answered", { count: q.answered })}</p>
          {q.options && <Distribution question={q} />}
          {q.mean !== undefined && (
            <p>
              {t("results.mean")}: {q.mean} · {t("results.median")}: {q.median}
              {q.min !== undefined &&
                ` · ${t("results.min")}: ${q.min} · ${t("results.max")}: ${String(q.max)}`}
            </p>
          )}
          {q.texts &&
            (q.texts.length === 0 ? (
              <EmptyState title={t("results.noTexts")} />
            ) : (
              <ul className="cm-texts">
                {q.texts.map((text, index) => (
                  <li key={`${q.code}-${String(index)}`}>{text}</li>
                ))}
              </ul>
            ))}
        </article>
      ))}
      <Button kind="tertiary" size="md" href={`${VERSIONS}${String(versionId)}/export/`}>
        {t("actions.exportCsv")}
      </Button>
    </Section>
  );
}
