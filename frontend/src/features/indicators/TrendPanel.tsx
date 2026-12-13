import { Button, TextArea } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { EmptyState, LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

import { INDICATORS } from "./api";
import TrendChart from "./TrendChart";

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
            <TrendChart points={numeric} references={references} unit={data.unit} />
          )}
          <div className="cm-table-scroll">
            <table className="cm-simple-table">
              <caption>{t("trend.tableCaption")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("columns.period")}</th>
                  <th scope="col">{t("columns.value")}</th>
                  <th scope="col">{t("trend.version")}</th>
                  <th scope="col">{t("trend.quality")}</th>
                  <th scope="col">{t("columns.source")}</th>
                  {can("indicators.validate_indicatorobservation") && (
                    <th scope="col">{t("trend.actions")}</th>
                  )}
                </tr>
              </thead>
              <tbody>
                {data.points.map((p) => (
                  <tr key={p.observation}>
                    <th scope="row">{p.period}</th>
                    <td>
                      {p.value !== null ? format.number(Number(p.value)) : p.qualitative_value}
                    </td>
                    <td>{p.definition_version}</td>
                    <td>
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
                    </td>
                    <td>{p.data_source}</td>
                    {can("indicators.validate_indicatorobservation") && (
                      <td>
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
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {actionError && <Notice kind="error">{actionError}</Notice>}
          {rejecting !== null && (
            <div className="cm-inline-form">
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
