import { Button, TextInput } from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldDef, FieldOption, Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";
import { KpiTile, PageHeader, StatusTag } from "@/design-system";
import type { components } from "@/shared/api/schema";

import PlanFollowUp from "./PlanFollowUp";
import { useInstitutionRelations } from "@/shared/institution/relations";

type Summary = components["schemas"]["ActionSummary"];

const ORIGINS = [
  "self_evaluation",
  "accreditation",
  "qualified_registration",
  "curricular",
  "learning_outcomes",
  "indicator",
  "other",
];
const PRIORITIES = ["low", "medium", "high"];

function ProgressForm({ row, onDone }: { row: Row; onDone: () => void }) {
  const { t } = useTranslation("improvement");
  const { can } = useAccess();
  const [error, setError] = useState<string | null>(null);
  if (!can("improvement_plans.change_improvementaction") || row.status === "verified") return null;

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("progress");
    try {
      await apiRequest(`/api/v1/improvement-plans/actions/${display(row.id)}/progress/`, {
        method: "POST",
        body: { progress: Number(value) },
      });
      setError(null);
      onDone();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("progressFailed"));
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="cm-form cm-form--compact">
      <TextInput
        id={`plan-progress-${display(row.id)}`}
        hideLabel
        size="sm"
        name="progress"
        type="number"
        min={0}
        max={100}
        defaultValue={display(row.progress)}
        labelText={t("columns.progress")}
      />
      <Button type="submit">{t("actions.updateProgress")}</Button>
      {error && (
        <span className="cm-error" role="alert">
          {error}
        </span>
      )}
    </form>
  );
}

export default function ImprovementPage() {
  const { t } = useTranslation("improvement");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const format = useFormatters();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [params, setParams] = useSearchParams();
  const selectedPlan = Number(params.get("plan")) || null;

  useEffect(() => {
    let cancelled = false;
    apiRequest<Summary>("/api/v1/improvement-plans/actions/summary/")
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const options = (group: string, values: string[]): FieldOption[] =>
    values.map((value) => ({ value, label: t(`enums.${group}.${value}`) }));
  const planFields: FieldDef[] = [
    { name: "title", label: t("columns.title"), type: "text", required: true },
    {
      name: "origin",
      label: t("columns.origin"),
      type: "select",
      options: options("origin", ORIGINS),
    },
    relations.unit({
      name: "responsible_unit",
      label: t("fields.responsibleUnit"),
      required: true,
    }),
    { name: "start_date", label: t("fields.startDate"), type: "date", required: true },
    { name: "end_date", label: t("columns.endDate"), type: "date", required: true },
  ];
  const post = (path: string) => apiRequest(path, { method: "POST" });

  return (
    <>
      <PageHeader title={t("title")} />
      {summary && (
        <section aria-label={t("sections.summary")} className="cm-kpi-grid">
          <KpiTile
            label={t("summary.total")}
            value={format.number(summary.total)}
            detail={t("summary.totalHelp")}
          />
          <KpiTile
            label={t("summary.overdue")}
            value={format.number(summary.overdue)}
            detail={t("summary.overdueHelp")}
            attention={summary.overdue > 0}
          />
          <KpiTile
            label={t("summary.completion")}
            value={format.percent(summary.completion_rate)}
            detail={t("summary.completionHelp")}
          />
        </section>
      )}
      <ResourceList
        title={t("sections.plans")}
        endpoint="/api/v1/improvement-plans/plans/"
        createPermission="improvement_plans.add_improvementplan"
        refreshKey={refresh}
        columns={[
          { key: "title", label: t("columns.title") },
          {
            key: "origin",
            label: t("columns.origin"),
            render: (row) => t(`enums.origin.${display(row.origin)}`),
          },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.planStatus.${display(row.status)}`)}
              />
            ),
          },
          { key: "end_date", label: t("columns.endDate") },
        ]}
        fields={planFields}
        rowActions={[
          {
            label: t("actions.followUp"),
            run: (row) => {
              setParams({ plan: display(row.id) });
              return Promise.resolve();
            },
          },
          {
            label: t("actions.activate"),
            visible: (row) =>
              row.status === "draft" && can("improvement_plans.change_improvementplan"),
            run: (row) =>
              post(`/api/v1/improvement-plans/plans/${display(row.id)}/activate/`).finally(() =>
                setRefresh((n) => n + 1),
              ),
          },
          {
            label: t("actions.close"),
            visible: (row) =>
              row.status === "active" && can("improvement_plans.change_improvementplan"),
            run: (row) =>
              post(`/api/v1/improvement-plans/plans/${display(row.id)}/close/`).finally(() =>
                setRefresh((n) => n + 1),
              ),
          },
        ]}
      />
      {selectedPlan !== null && <PlanFollowUp key={selectedPlan} planId={selectedPlan} />}
      <ResourceList
        title={t("sections.actions")}
        endpoint="/api/v1/improvement-plans/actions/"
        createPermission="improvement_plans.add_improvementaction"
        refreshKey={refresh}
        columns={[
          { key: "description", label: t("columns.description") },
          { key: "deadline", label: t("columns.deadline") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.actionStatus.${display(row.status)}`)}
              />
            ),
          },
          {
            key: "progress",
            label: t("columns.progress"),
            render: (row) => <ProgressForm row={row} onDone={() => setRefresh((n) => n + 1)} />,
          },
        ]}
        fields={[
          {
            name: "plan",
            label: t("fields.plan"),
            type: "relation",
            endpoint: "/api/v1/improvement-plans/plans/",
            optionLabel: "title",
            required: true,
            // An action always belongs to a plan; the plan can be created on the spot.
            create: {
              title: t("entities.plan"),
              endpoint: "/api/v1/improvement-plans/plans/",
              permission: "improvement_plans.add_improvementplan",
              fields: planFields,
            },
          },
          {
            name: "description",
            label: t("columns.description"),
            type: "textarea",
            required: true,
          },
          { name: "deadline", label: t("columns.deadline"), type: "date", required: true },
          { name: "start_date", label: t("fields.startDate"), type: "date" },
          {
            name: "expected_deliverable",
            label: t("fields.expectedDeliverable"),
            type: "textarea",
          },
          { name: "resources", label: t("fields.resources"), type: "textarea" },
          {
            name: "priority",
            label: t("fields.priority"),
            type: "select",
            options: options("priority", PRIORITIES),
          },
        ]}
        rowActions={[
          {
            label: t("actions.acceptDeliverable"),
            visible: (row) =>
              row.deliverable_status === "submitted" &&
              can("improvement_plans.verify_improvementaction"),
            confirm: () => t("confirm.acceptDeliverable"),
            run: (row) =>
              apiRequest(
                `/api/v1/improvement-plans/actions/${display(row.id)}/review-deliverable/`,
                {
                  method: "POST",
                  body: { accept: true },
                },
              ).finally(() => setRefresh((n) => n + 1)),
          },
          {
            label: t("actions.rejectDeliverable"),
            danger: true,
            visible: (row) =>
              row.deliverable_status === "submitted" &&
              can("improvement_plans.verify_improvementaction"),
            input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
            run: (row, notes) =>
              apiRequest(
                `/api/v1/improvement-plans/actions/${display(row.id)}/review-deliverable/`,
                {
                  method: "POST",
                  body: { accept: false, notes },
                },
              ).finally(() => setRefresh((n) => n + 1)),
          },
          {
            label: t("actions.verify"),
            visible: (row) =>
              row.status === "completed" && can("improvement_plans.verify_improvementaction"),
            run: (row) =>
              post(`/api/v1/improvement-plans/actions/${display(row.id)}/verify/`).finally(() =>
                setRefresh((n) => n + 1),
              ),
          },
        ]}
      />
    </>
  );
}
