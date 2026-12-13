import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { KpiTile, LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import ResourceList, { display } from "@/shared/components/ResourceList";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Dimensions = components["schemas"]["PlanDimensions"];

const BASE = "/api/v1/improvement-plans/";
const DIRECTIONS = ["increase", "decrease", "maintain", "qualitative"];
const JUDGMENTS = ["effective", "partially_effective", "not_effective", "inconclusive"];
const DECISIONS = ["continue", "modify", "close", "replace"];

/**
 * Follow-up of one plan: execution, deliverables and effectiveness are separate dimensions and
 * are never combined into a single score.
 */
export default function PlanFollowUp({ planId }: { planId: number }) {
  const { t } = useTranslation("improvement");
  const { can } = useAccess();
  const format = useFormatters();
  const [refresh, setRefresh] = useState(0);
  const dims = useApiData<Dimensions>(
    `${BASE}plans/${String(planId)}/dimensions/`,
    t("followUp.error"),
  );
  const bump = () => {
    setRefresh((n) => n + 1);
    dims.reload();
  };
  const pct = (v: number | null | undefined) =>
    v === null || v === undefined ? "—" : format.percent(v);

  return (
    <Section title={t("followUp.title")} description={t("followUp.help")} level={2}>
      {dims.error && <Notice kind="error">{dims.error}</Notice>}
      {!dims.data && !dims.error && <LoadingState />}
      {dims.data && (
        <section className="cm-kpi-grid" aria-label={t("followUp.dimensions")}>
          <KpiTile
            label={t("followUp.execution")}
            value={pct(dims.data.execution.verified_percent)}
            detail={t("followUp.executionDetail", {
              actions: dims.data.execution.actions,
              overdue: dims.data.execution.overdue,
            })}
            attention={dims.data.execution.overdue > 0}
          />
          <KpiTile
            label={t("followUp.deliverables")}
            value={`${format.number(dims.data.deliverables.accepted)} / ${format.number(dims.data.deliverables.expected)}`}
            detail={t("followUp.deliverablesDetail")}
          />
          <KpiTile
            label={t("followUp.effectiveness")}
            value={`${format.number(dims.data.effectiveness.evaluated)} / ${format.number(dims.data.effectiveness.objectives)}`}
            detail={t("followUp.effectivenessDetail")}
          />
        </section>
      )}
      <ResourceList
        title={t("followUp.objectives")}
        endpoint={`${BASE}objectives/?plan=${String(planId)}`}
        createPermission="improvement_plans.add_improvementobjective"
        fixedValues={{ plan: planId }}
        refreshKey={refresh}
        columns={[
          { key: "description", label: t("columns.description") },
          {
            key: "direction",
            label: t("fields.direction"),
            render: (row) => t(`enums.direction.${display(row.direction)}`),
          },
          { key: "baseline_value", label: t("fields.baseline") },
          { key: "target_value", label: t("fields.target") },
          { key: "target_date", label: t("fields.targetDate") },
          {
            key: "effectiveness",
            label: t("fields.effectiveness"),
            render: (row) => t(`enums.effectiveness.${display(row.effectiveness)}`),
          },
        ]}
        fields={[
          {
            name: "description",
            label: t("columns.description"),
            type: "textarea",
            required: true,
          },
          { name: "expected_outcome", label: t("fields.expectedOutcome"), type: "textarea" },
          {
            name: "direction",
            label: t("fields.direction"),
            type: "select",
            required: true,
            options: DIRECTIONS.map((d) => ({ value: d, label: t(`enums.direction.${d}`) })),
          },
          {
            name: "indicator",
            label: t("fields.indicator"),
            type: "relation",
            endpoint: "/api/v1/indicators/definitions/?status=published&is_current=true",
          },
          { name: "unit_of_measure", label: t("fields.unitOfMeasure"), type: "text" },
          { name: "baseline_value", label: t("fields.baseline"), type: "number" },
          { name: "baseline_date", label: t("fields.baselineDate"), type: "date" },
          { name: "target_value", label: t("fields.target"), type: "number" },
          { name: "target_date", label: t("fields.targetDate"), type: "date" },
        ]}
      />
      <ResourceList
        title={t("followUp.measurements")}
        endpoint={`${BASE}measurements/?objective__plan=${String(planId)}`}
        createPermission="improvement_plans.add_outcomemeasurement"
        refreshKey={refresh}
        columns={[
          { key: "objective", label: t("fields.objective") },
          { key: "measured_on", label: t("fields.measuredOn") },
          { key: "value", label: t("fields.value") },
          { key: "qualitative_result", label: t("fields.qualitativeResult") },
          { key: "recorded_by_username", label: t("fields.recordedBy") },
        ]}
        fields={[
          {
            name: "objective",
            label: t("fields.objective"),
            type: "relation",
            endpoint: `${BASE}objectives/?plan=${String(planId)}`,
            optionLabel: "description",
            required: true,
          },
          { name: "measured_on", label: t("fields.measuredOn"), type: "date", required: true },
          { name: "value", label: t("fields.value"), type: "number" },
          { name: "qualitative_result", label: t("fields.qualitativeResult"), type: "textarea" },
          { name: "notes", label: t("fields.notes"), type: "textarea" },
        ]}
      />
      <ResourceList
        title={t("followUp.evaluations")}
        description={t("followUp.evaluationsHelp")}
        endpoint={`${BASE}evaluations/?objective__plan=${String(planId)}`}
        createPermission="improvement_plans.add_effectivenessevaluation"
        refreshKey={refresh}
        columns={[
          { key: "objective", label: t("fields.objective") },
          { key: "evaluated_on", label: t("fields.evaluatedOn") },
          {
            key: "judgment",
            label: t("fields.effectiveness"),
            render: (row) => t(`enums.effectiveness.${display(row.judgment)}`),
          },
          {
            key: "decision",
            label: t("fields.decision"),
            render: (row) => t(`enums.followUp.${display(row.decision)}`),
          },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.evaluationStatus.${display(row.status)}`)}
              />
            ),
          },
          { key: "evaluator_username", label: t("fields.evaluator") },
        ]}
        fields={[
          {
            name: "objective",
            label: t("fields.objective"),
            type: "relation",
            endpoint: `${BASE}objectives/?plan=${String(planId)}`,
            optionLabel: "description",
            required: true,
          },
          { name: "evaluated_on", label: t("fields.evaluatedOn"), type: "date", required: true },
          { name: "methodology", label: t("fields.methodology"), type: "textarea", required: true },
          { name: "analysis", label: t("fields.analysis"), type: "textarea", required: true },
          { name: "unintended_consequences", label: t("fields.unintended"), type: "textarea" },
          { name: "sustainability", label: t("fields.sustainability"), type: "textarea" },
          {
            name: "judgment",
            label: t("fields.effectiveness"),
            type: "select",
            required: true,
            options: JUDGMENTS.map((j) => ({ value: j, label: t(`enums.effectiveness.${j}`) })),
          },
          {
            name: "decision",
            label: t("fields.decision"),
            type: "select",
            required: true,
            options: DECISIONS.map((d) => ({ value: d, label: t(`enums.followUp.${d}`) })),
          },
        ]}
        rowActions={[
          {
            label: t("actions.approve"),
            visible: (row) =>
              row.status !== "approved" && can("improvement_plans.approve_effectivenessevaluation"),
            confirm: () => t("followUp.confirmApprove"),
            run: (row) =>
              apiRequest(`${BASE}evaluations/${display(row.id)}/approve/`, {
                method: "POST",
              }).finally(bump),
          },
        ]}
      />
    </Section>
  );
}
