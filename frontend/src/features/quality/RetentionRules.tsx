import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldDef, Row } from "@/shared/components/ResourceList";

import { KINDS, QUALITY } from "./api";

/** How long the institution keeps archived processes of each kind. CurMan only shows when the
 * period is reached; disposal happens in the institution's records-management system. */
export default function RetentionRules() {
  const { t } = useTranslation("quality");
  const { can } = useAccess();
  const fields: FieldDef[] = [
    {
      name: "kind",
      label: t("columns.kind"),
      type: "select",
      required: true,
      options: KINDS.map((k) => ({ value: k, label: t(`kind.${k}`) })),
    },
    {
      name: "retention_years",
      label: t("retention.years"),
      type: "number",
      required: true,
    },
    {
      name: "basis",
      label: t("retention.basis"),
      type: "textarea",
      required: true,
      helperText: t("retention.basisHelp"),
    },
    {
      name: "disposition",
      label: t("retention.disposition"),
      type: "textarea",
      helperText: t("retention.dispositionHelp"),
    },
  ];
  return (
    <ResourceList
      title={t("retention.title")}
      description={t("retention.help")}
      endpoint={`${QUALITY}/retention-rules/`}
      fields={fields}
      createPermission="quality_processes.add_retentionrule"
      edit={{ fields: fields.slice(1), permission: "quality_processes.change_retentionrule" }}
      columns={[
        {
          key: "kind",
          label: t("columns.kind"),
          render: (row: Row) => t(`kind.${display(row.kind)}`),
        },
        { key: "retention_years", label: t("retention.years") },
        { key: "basis", label: t("retention.basis") },
        { key: "disposition", label: t("retention.disposition") },
      ]}
      rowActions={
        can("quality_processes.delete_retentionrule")
          ? [
              {
                label: t("retention.delete"),
                danger: true,
                confirm: (row: Row) =>
                  t("retention.confirmDelete", { kind: t(`kind.${display(row.kind)}`) }),
                run: (row: Row) =>
                  apiRequest(`${QUALITY}/retention-rules/${display(row.id)}/`, {
                    method: "DELETE",
                  }),
              },
            ]
          : []
      }
    />
  );
}
