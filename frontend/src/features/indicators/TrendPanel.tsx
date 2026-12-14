import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TextArea,
} from "@carbon/react";
import { lazy, Suspense, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { EmptyState, LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

import { INDICATORS } from "./api";

// Carbon Charts (D3) only loads when a trend is shown.
const TrendChart = lazy(() => import("./TrendChart"));

type Trend = components["schemas"]["Trend"];

export default function TrendPanel({
  definitionId,
  onClose,
}: {
  definitionId: number;
  onClose: () => void;
}) {
  const { t } = useTranslation("indicators");
  const { can } = useAccess();
  const format = useFormatters();
  const { data, error, reload } = useApiData<Trend>(
    `${INDICATORS}/definitions/${String(definitionId)}/trend/`,
    t("errors.trend"),
  );
  const [rejecting, setRejecting] = useState<number | null>(null);
  const [rejectNotes, setRejectNotes] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;

  const numeric = data.points
    .filter((p) => p.value !== null)
    .map((p) => ({ period: p.period, value: Number(p.value), version: p.definition_version }));
  const references = [
    data.target !== null ? { label: t("trend.target"), value: Number(data.target) } : null,
    data.baseline !== null ? { label: t("trend.baseline"), value: Number(data.baseline) } : null,
  ].filter((r): r is { label: string; value: number } => r !== null);

  async function validate(observation: number, decision: "validated" | "rejected", notes = "") {
    setActionError(null);
    try {
      await apiRequest(`${INDICATORS}/observations/${String(observation)}/validate/`, {
        method: "POST",
        body: { decision, notes },
      });
      setRejecting(null);
      setRejectNotes("");
      reload();
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : t("errors.validate"));
    }
  }

  return (
    <Section
      title={t("trend.title", { name: data.name, unit: data.unit_label })}
      level={2}
      actions={
        <Button kind="ghost" size="md" onClick={onClose}>
          {t("actions.close")}
        </Button>
      }
    >
      <p className="cm-help">
        {t(`direction.${data.direction}`)} · {t(`frequency.${data.frequency}`)}
        {data.baseline_period &&
          ` · ${t("trend.baselinePeriod", { period: data.baseline_period })}`}
      </p>
      {!data.comparable && <Notice kind="warning">{t("trend.notComparable")}</Notice>}
      {data.points.length === 0 ? (
        <EmptyState title={t("trend.empty")} />
      ) : (
        <>
          {numeric.length > 0 && (
            <Suspense fallback={<LoadingState />}>
              <TrendChart points={numeric} references={references} unit={data.unit} />
            </Suspense>
          )}
          <div className="cm-table-scroll">
            <Table size="sm">
              <caption>{t("trend.tableCaption")}</caption>
              <TableHead>
                <TableRow>
                  <TableHeader scope="col">{t("columns.period")}</TableHeader>
                  <TableHeader scope="col">{t("columns.value")}</TableHeader>
                  <TableHeader scope="col">{t("trend.version")}</TableHeader>
                  <TableHeader scope="col">{t("trend.quality")}</TableHeader>
                  <TableHeader scope="col">{t("trend.alert")}</TableHeader>
                  <TableHeader scope="col">{t("columns.source")}</TableHeader>
                  {can("indicators.validate_indicatorobservation") && (
                    <TableHeader scope="col">{t("trend.actions")}</TableHeader>
                  )}
                </TableRow>
              </TableHead>
              <TableBody>
                {data.points.map((p) => (
                  <TableRow key={p.observation}>
                    <TableHeader scope="row">{p.period}</TableHeader>
                    <TableCell>
                      {p.value !== null ? format.number(Number(p.value)) : p.qualitative_value}
                    </TableCell>
                    <TableCell>{p.definition_version}</TableCell>
                    <TableCell>
                      <StatusTag
                        status={
                          p.validation === "validated"
                            ? "verified"
                            : p.validation === "rejected"
                              ? "rejected"
                              : "pending"
                        }
                        label={t(`validation.${p.validation}`)}
                      />
                    </TableCell>
                    <TableCell>
                      {p.alert_level && (
                        <StatusTag
                          status={p.alert_level}
                          tone={
                            p.alert_level === "critical"
                              ? "danger"
                              : p.alert_level === "warning"
                                ? "warning"
                                : "success"
                          }
                          label={t(`alert.${p.alert_level}`)}
                        />
                      )}
                    </TableCell>
                    <TableCell>{p.data_source}</TableCell>
                    {can("indicators.validate_indicatorobservation") && (
                      <TableCell>
                        <Button
                          kind="ghost"
                          size="sm"
                          onClick={() => void validate(p.observation, "validated")}
                        >
                          {t("actions.validate")}
                        </Button>
                        <Button
                          kind="danger--ghost"
                          size="sm"
                          onClick={() => setRejecting(p.observation)}
                        >
                          {t("actions.rejectData")}
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {actionError && <Notice kind="error">{actionError}</Notice>}
          {rejecting !== null && (
            <div className="cm-form">
              <TextArea
                id="reject-notes"
                labelText={t("trend.rejectReason")}
                rows={2}
                value={rejectNotes}
                onChange={(event) => setRejectNotes(event.target.value)}
              />
              <Button
                kind="danger"
                size="md"
                disabled={!rejectNotes.trim()}
                onClick={() => void validate(rejecting, "rejected", rejectNotes)}
              >
                {t("actions.rejectData")}
              </Button>
              <Button kind="ghost" size="md" onClick={() => setRejecting(null)}>
                {t("actions.cancel")}
              </Button>
            </div>
          )}
        </>
      )}
    </Section>
  );
}
