import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";

const post = (path: string, body: unknown = {}) => apiRequest(path, { method: "POST", body });

export default function EvaluationPage() {
  const { t } = useTranslation("evaluation");
  const { can } = useAccess();
  const evaluation = (row: Row) => `/api/v1/evaluation/evaluations/${display(row.id)}`;

  return (
    <>
      <h1>{t("title")}</h1>
      <ResourceList
        title={t("sections.models")}
        endpoint="/api/v1/evaluation/models/"
        createPermission="evaluation_engine.add_evaluationmodel"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "version", label: t("columns.version") },
          { key: "name", label: t("columns.name") },
          { key: "status", label: t("columns.status") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "scale_min", label: t("fields.scaleMin"), type: "number" },
          { name: "scale_max", label: t("fields.scaleMax"), type: "number" },
        ]}
        rowActions={[
          {
            label: t("actions.publish"),
            visible: (row) =>
              row.status === "draft" && can("evaluation_engine.publish_evaluationmodel"),
            run: (row) => post(`/api/v1/evaluation/models/${display(row.id)}/publish/`),
          },
        ]}
      />
      <ResourceList
        title={t("sections.evaluations")}
        endpoint="/api/v1/evaluation/evaluations/"
        createPermission="evaluation_engine.add_evaluation"
        columns={[
          { key: "name", label: t("columns.name") },
          { key: "period", label: t("columns.period") },
          { key: "status", label: t("columns.status") },
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "period", label: t("columns.period"), type: "text" },
          {
            name: "model",
            label: t("fields.model"),
            type: "relation",
            endpoint: "/api/v1/evaluation/models/?status=published",
            optionLabel: "name",
            required: true,
          },
          {
            name: "subject_unit",
            label: t("fields.subjectUnit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
            required: true,
          },
        ]}
        rowActions={[
          {
            label: t("actions.calculate"),
            visible: (row) => row.status === "open" && can("evaluation_engine.change_evaluation"),
            run: (row) => post(`${evaluation(row)}/calculate/`),
          },
          {
            label: t("actions.close"),
            visible: (row) => row.status === "open" && can("evaluation_engine.close_evaluation"),
            run: (row) => post(`${evaluation(row)}/close/`),
          },
        ]}
      />
      <ResourceList
        title={t("sections.results")}
        endpoint="/api/v1/evaluation/results/"
        searchable={false}
        columns={[
          { key: "evaluation", label: t("columns.evaluation") },
          { key: "sequence", label: t("columns.sequence") },
          { key: "total", label: t("columns.total") },
          { key: "is_final", label: t("columns.final") },
        ]}
      />
    </>
  );
}
