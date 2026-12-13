import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";

import { BASE, post } from "./api";
import EvaluationDetail from "./EvaluationDetail";
import ModelDetail from "./ModelDetail";
import { PageHeader, StatusTag } from "@/design-system";
import { useInstitutionRelations } from "@/shared/institution/relations";

interface ModelSelection {
  id: number;
  label: string;
  editable: boolean;
}

interface EvaluationSelection {
  id: number;
  modelId: number;
  label: string;
  open: boolean;
}

export default function EvaluationPage() {
  const { t } = useTranslation("evaluation");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [model, setModel] = useState<ModelSelection | null>(null);
  const [evaluation, setEvaluation] = useState<EvaluationSelection | null>(null);
  const [refresh, setRefresh] = useState(0);
  const evaluationPath = (row: Row) => `${BASE}/evaluations/${display(row.id)}`;
  const select = (run: () => void) => () => {
    run();
    return Promise.resolve();
  };

  return (
    <>
      <PageHeader title={t("title")} description={t("intro")} />
      <ResourceList
        title={t("sections.models")}
        endpoint={`${BASE}/models/`}
        createPermission="evaluation_engine.add_evaluationmodel"
        refreshKey={refresh}
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "version", label: t("columns.version") },
          { key: "name", label: t("columns.name") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.modelStatus.${display(row.status)}`)}
              />
            ),
          },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "description", label: t("fields.description"), type: "textarea" },
          { name: "scale_min", label: t("fields.scaleMin"), type: "number" },
          { name: "scale_max", label: t("fields.scaleMax"), type: "number" },
          { name: "decimals", label: t("fields.decimals"), type: "number" },
          {
            name: "missing_policy",
            label: t("fields.missingPolicy"),
            type: "select",
            options: ["ignore", "zero", "error"].map((value) => ({
              value,
              label: t(`enums.missingPolicy.${value}`),
            })),
          },
        ]}
        rowActions={[
          {
            label: t("actions.open"),
            run: (row) =>
              select(() =>
                setModel({
                  id: Number(row.id),
                  label: `${display(row.code)} v${display(row.version)} — ${display(row.name)}`,
                  editable: row.status === "draft",
                }),
              )(),
          },
          {
            label: t("actions.publish"),
            visible: (row) =>
              row.status === "draft" && can("evaluation_engine.publish_evaluationmodel"),
            confirm: (row) => t("common:confirm.publish", { name: display(row.name) }),
            run: (row) => post(`${BASE}/models/${display(row.id)}/publish/`),
          },
          {
            label: t("actions.newVersion"),
            visible: (row) =>
              row.status === "published" && can("evaluation_engine.add_evaluationmodel"),
            run: (row) => post(`${BASE}/models/${display(row.id)}/new-version/`),
          },
        ]}
      />
      {model && (
        <ModelDetail
          key={model.id}
          id={model.id}
          label={model.label}
          editable={model.editable}
          onClose={() => setModel(null)}
        />
      )}
      <ResourceList
        title={t("sections.evaluations")}
        endpoint={`${BASE}/evaluations/`}
        createPermission="evaluation_engine.add_evaluation"
        refreshKey={refresh}
        columns={[
          { key: "name", label: t("columns.name") },
          { key: "period", label: t("columns.period") },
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
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "period", label: t("columns.period"), type: "text" },
          {
            name: "model",
            label: t("fields.model"),
            type: "relation",
            endpoint: `${BASE}/models/?status=published`,
            optionLabel: "name",
            required: true,
            // Only published models can be applied; they are managed in the section above.
            prerequisite: { label: t("prerequisites.publishedModel") },
          },
          relations.unit({ name: "subject_unit", label: t("fields.subjectUnit"), required: true }),
        ]}
        rowActions={[
          {
            label: t("actions.open"),
            run: (row) =>
              select(() =>
                setEvaluation({
                  id: Number(row.id),
                  modelId: Number(row.model),
                  label: display(row.name),
                  open: row.status === "open",
                }),
              )(),
          },
          {
            label: t("actions.close"),
            visible: (row) => row.status === "open" && can("evaluation_engine.close_evaluation"),
            confirm: () => t("common:confirm.closeEvaluation"),
            run: async (row) => {
              await post(`${evaluationPath(row)}/close/`);
              setEvaluation(null);
              setRefresh((n) => n + 1);
            },
          },
        ]}
      />
      {evaluation && (
        <EvaluationDetail
          key={evaluation.id}
          id={evaluation.id}
          modelId={evaluation.modelId}
          label={evaluation.label}
          open={evaluation.open}
          onClose={() => setEvaluation(null)}
        />
      )}
    </>
  );
}
