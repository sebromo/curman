import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { EmptyState, KpiTile, LoadingState, Notice, PageHeader, Section } from "@/design-system";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Summary = components["schemas"]["WorkSummary"];
type Item = components["schemas"]["WorkItem"];

function ItemTable({ items, caption }: { items: Item[]; caption: string }) {
  const { t } = useTranslation("workspace");
  const format = useFormatters();
  if (items.length === 0) return <EmptyState title={t("empty")} />;
  return (
    <TableContainer>
      <Table size="md" aria-label={caption}>
        <TableHead>
          <TableRow>
            <TableHeader>{t("columns.kind")}</TableHeader>
            <TableHeader>{t("columns.title")}</TableHeader>
            <TableHeader>{t("columns.detail")}</TableHeader>
            <TableHeader>{t("columns.due")}</TableHeader>
          </TableRow>
        </TableHead>
        <TableBody>
          {items.map((item) => (
            <TableRow key={`${item.kind}-${String(item.id)}-${item.title}`}>
              <TableCell>{t(`kinds.${item.kind}`, { defaultValue: item.kind })}</TableCell>
              <TableCell>
                <Link to={item.link}>{item.title}</Link>
              </TableCell>
              <TableCell>{item.detail}</TableCell>
              <TableCell>
                {item.due_date ? format.date(item.due_date) : t("noDate")}
                {item.overdue && <span className="cm-overdue"> · {t("overdue")}</span>}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

export default function MyWorkPage() {
  const { t } = useTranslation("workspace");
  const format = useFormatters();
  const { data, error, loading } = useApiData<Summary>(
    "/api/v1/workspace/my-work/",
    t("errors.load"),
  );

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      {loading && !data && <LoadingState />}
      {error && <Notice kind="error">{error}</Notice>}
      {data && !data.linked_person && <Notice kind="warning">{t("notLinked")}</Notice>}
      {data && (
        <>
          <section aria-label={t("sections.counts")} className="cm-kpi-grid">
            <KpiTile label={t("counts.todo")} value={format.number(data.counts.todo)} />
            <KpiTile
              label={t("counts.overdue")}
              value={format.number(data.counts.overdue)}
              attention={data.counts.overdue > 0}
            />
            <KpiTile
              label={t("counts.review")}
              value={format.number(data.counts.awaiting_my_review)}
            />
            <KpiTile label={t("counts.upcoming")} value={format.number(data.counts.upcoming)} />
            <KpiTile
              label={t("counts.unread")}
              value={format.number(data.counts.unread_notifications)}
              to="/notifications"
            />
          </section>
          <Section title={t("sections.overdue")}>
            <ItemTable items={data.overdue} caption={t("sections.overdue")} />
          </Section>
          <Section title={t("sections.todo")}>
            <ItemTable items={data.todo} caption={t("sections.todo")} />
          </Section>
          <Section title={t("sections.review")}>
            <ItemTable items={data.awaiting_review} caption={t("sections.review")} />
          </Section>
          <Section title={t("sections.upcoming")}>
            <ItemTable items={data.upcoming} caption={t("sections.upcoming")} />
          </Section>
        </>
      )}
    </>
  );
}
