import { useTranslation } from "react-i18next";

import ResourceList from "@/shared/components/ResourceList";

import { BASE } from "./api";

/** Institution-wide catalogs used by course assessment: methods and mastery scales with levels.
 * Records are deactivated, never deleted, so published curricula keep their meaning. */
export default function Catalogs() {
  const { t } = useTranslation("outcomes");
  return (
    <>
      <ResourceList
        title={t("sections.methods")}
        endpoint={`${BASE}/assessment-methods/`}
        createPermission="learning_outcomes.add_assessmentmethod"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "name_en", label: t("fields.nameEn"), type: "text" },
          { name: "description", label: t("columns.levelDescription"), type: "textarea" },
        ]}
        edit={{
          permission: "learning_outcomes.change_assessmentmethod",
          fields: [
            { name: "name", label: t("columns.name"), type: "text", required: true },
            { name: "name_en", label: t("fields.nameEn"), type: "text" },
            { name: "description", label: t("columns.levelDescription"), type: "textarea" },
            { name: "is_active", label: t("columns.active"), type: "checkbox" },
          ],
        }}
      />
      <ResourceList
        title={t("sections.scales")}
        endpoint={`${BASE}/mastery-scales/`}
        createPermission="learning_outcomes.add_masteryscale"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "name_en", label: t("fields.nameEn"), type: "text" },
          { name: "description", label: t("columns.levelDescription"), type: "textarea" },
        ]}
        edit={{
          permission: "learning_outcomes.change_masteryscale",
          fields: [
            { name: "name", label: t("columns.name"), type: "text", required: true },
            { name: "name_en", label: t("fields.nameEn"), type: "text" },
            { name: "description", label: t("columns.levelDescription"), type: "textarea" },
            { name: "is_active", label: t("columns.active"), type: "checkbox" },
          ],
        }}
      />
      <ResourceList
        title={t("sections.masteryLevels")}
        endpoint={`${BASE}/mastery-levels/`}
        searchable={false}
        createPermission="learning_outcomes.add_masterylevel"
        columns={[
          { key: "scale_name", label: t("columns.scale"), sortable: false },
          { key: "order", label: t("columns.order") },
          { key: "name", label: t("columns.name") },
          { key: "value", label: t("columns.value") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          {
            name: "scale",
            label: t("columns.scale"),
            type: "relation",
            endpoint: `${BASE}/mastery-scales/?is_active=true`,
            required: true,
          },
          { name: "order", label: t("columns.order"), type: "number", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "name_en", label: t("fields.nameEn"), type: "text" },
          { name: "description", label: t("columns.levelDescription"), type: "textarea" },
          { name: "value", label: t("columns.value"), type: "number" },
        ]}
        edit={{
          permission: "learning_outcomes.change_masterylevel",
          fields: [
            { name: "name", label: t("columns.name"), type: "text", required: true },
            { name: "name_en", label: t("fields.nameEn"), type: "text" },
            { name: "description", label: t("columns.levelDescription"), type: "textarea" },
            { name: "is_active", label: t("columns.active"), type: "checkbox" },
          ],
        }}
      />
    </>
  );
}
