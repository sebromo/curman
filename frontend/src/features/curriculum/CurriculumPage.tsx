import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldOption } from "@/shared/components/ResourceList";

const LEVELS = [
  "technical",
  "technological",
  "undergraduate",
  "specialization",
  "masters",
  "doctorate",
];
const MODALITIES = ["on_site", "virtual", "blended", "distance"];

export default function CurriculumPage() {
  const { t } = useTranslation("curriculum");
  const { can } = useAccess();
  const options = (group: string, values: string[]): FieldOption[] =>
    values.map((value) => ({ value, label: t(`enums.${group}.${value}`) }));

  return (
    <>
      <h1>{t("title")}</h1>
      <ResourceList
        title={t("sections.programs")}
        endpoint="/api/v1/curriculum/programs/"
        createPermission="curriculum.add_academicprogram"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "level", label: t("columns.level") },
          { key: "modality", label: t("columns.modality") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          {
            name: "level",
            label: t("columns.level"),
            type: "select",
            required: true,
            options: options("level", LEVELS),
          },
          {
            name: "modality",
            label: t("columns.modality"),
            type: "select",
            required: true,
            options: options("modality", MODALITIES),
          },
          {
            name: "unit",
            label: t("fields.unit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
            required: true,
          },
        ]}
      />
      <ResourceList
        title={t("sections.versions")}
        endpoint="/api/v1/curriculum/versions/"
        searchable={false}
        createPermission="curriculum.add_curriculumversion"
        columns={[
          { key: "program", label: t("columns.program") },
          { key: "label", label: t("columns.label") },
          { key: "status", label: t("columns.status") },
          { key: "effective_from", label: t("columns.effectiveFrom") },
        ]}
        fields={[
          {
            name: "program",
            label: t("columns.program"),
            type: "relation",
            endpoint: "/api/v1/curriculum/programs/",
            required: true,
          },
          { name: "label", label: t("columns.label"), type: "text", required: true },
          { name: "effective_from", label: t("columns.effectiveFrom"), type: "date" },
        ]}
        rowActions={[
          {
            label: t("actions.publish"),
            visible: (row) => row.status === "draft" && can("curriculum.publish_curriculumversion"),
            run: (row) =>
              apiRequest(`/api/v1/curriculum/versions/${display(row.id)}/publish/`, {
                method: "POST",
              }),
          },
        ]}
      />
    </>
  );
}
