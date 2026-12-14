import { Button } from "@carbon/react";
import { useTranslation } from "react-i18next";

import ResourceList from "@/shared/components/ResourceList";
import type { FieldDef } from "@/shared/components/ResourceList";

import { BASE } from "./api";

interface Props {
  id: number;
  label: string;
  editable: boolean;
  onClose: () => void;
}

/** Structure of one model version: criteria tree, scale levels and result bands. */
export default function ModelDetail({ id, label, editable, onClose }: Props) {
  const { t } = useTranslation("evaluation");
  const edit = "evaluation_engine.add_evaluationmodel";
  // Published versions are immutable: no create forms (the backend refuses changes anyway).
  const only = (fields: FieldDef[]) => (editable ? fields : undefined);
  const fixed = { model: id };

  return (
    <section className="cm-section" aria-labelledby="evaluation-model-title">
      <div className="cm-section__header">
        <h2 id="evaluation-model-title">{label}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("actions.closePanel")}
        </Button>
      </div>
      {!editable && <p className="cm-muted">{t("model.locked")}</p>}
      <ResourceList
        title={t("model.criteria")}
        endpoint={`${BASE}/criteria/?model=${id}`}
        createPermission={edit}
        fixedValues={fixed}
        pageSize={50}
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "parent", label: t("model.parent") },
          { key: "weight", label: t("model.weight") },
        ]}
        fields={only([
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "weight", label: t("model.weight"), type: "number", required: true },
          {
            name: "parent",
            label: t("model.parent"),
            type: "relation",
            endpoint: `${BASE}/criteria/?model=${id}`,
            optionLabel: "code",
          },
        ])}
      />
      <ResourceList
        title={t("model.levels")}
        endpoint={`${BASE}/levels/?model=${id}`}
        searchable={false}
        createPermission={edit}
        fixedValues={fixed}
        columns={[
          { key: "value", label: t("model.value") },
          { key: "label", label: t("model.label") },
          { key: "description", label: t("model.description") },
        ]}
        fields={only([
          { name: "value", label: t("model.value"), type: "number", required: true },
          { name: "label", label: t("model.label"), type: "text", required: true },
          { name: "description", label: t("model.description"), type: "textarea" },
        ])}
      />
      <ResourceList
        title={t("model.bands")}
        endpoint={`${BASE}/bands/?model=${id}`}
        searchable={false}
        createPermission={edit}
        fixedValues={fixed}
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "label", label: t("model.label") },
          { key: "min_value", label: t("model.min") },
          { key: "max_value", label: t("model.max") },
        ]}
        fields={only([
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "label", label: t("model.label"), type: "text", required: true },
          { name: "min_value", label: t("model.min"), type: "number", required: true },
          { name: "max_value", label: t("model.max"), type: "number", required: true },
        ])}
      />
    </section>
  );
}
