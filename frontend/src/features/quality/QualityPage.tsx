import { useState } from "react";
import { useTranslation } from "react-i18next";

import ResourceList, { display } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { KINDS, QUALITY, SUBJECTS } from "./api";
import ProcessDetail from "./ProcessDetail";

export default function QualityPage() {
  const { t } = useTranslation("quality");
  const format = useFormatters();
  const [kind, setKind] = useState<(typeof KINDS)[number]>("self_evaluation");
  const [selected, setSelected] = useState<number | null>(null);

  return (
    <>
      <h1>{t("title")}</h1>
      <p className="muted">{t("intro")}</p>
      <div role="tablist" aria-label={t("title")} className="tabs">
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={kind === k}
            onClick={() => {
              setKind(k);
              setSelected(null);
            }}
          >
            {t(`kind.${k}`)}
          </button>
        ))}
      </div>
      {selected !== null && <ProcessDetail id={selected} onClose={() => setSelected(null)} />}
      <ResourceList
        key={kind}
        title={t(`kind.${kind}`)}
        endpoint={`${QUALITY}/processes/?kind=${kind}`}
        createPermission="quality_processes.add_qualityprocess"
        fixedValues={{ kind }}
        columns={[
          { key: "name", label: t("columns.name") },
          {
            key: "program_label",
            label: t("columns.subject"),
            render: (row) => display(row.program_label) || t("subject.institution"),
          },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => t(`status.${display(row.status)}`),
          },
          { key: "framework_version_label", label: t("columns.version") },
          {
            key: "reference_date",
            label: t("columns.referenceDate"),
            render: (row) => (row.reference_date ? format.day(display(row.reference_date)) : ""),
          },
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          ...(kind === "self_evaluation"
            ? []
            : [
                {
                  name: "process_type",
                  label: t("columns.procedure"),
                  type: "relation" as const,
                  endpoint: `/api/v1/regulatory/process-types/?domain=${kind === "accreditation" ? "cna" : "men"}`,
                  required: true,
                },
              ]),
          {
            name: "subject_kind",
            label: t("columns.subject"),
            type: "select",
            required: true,
            options: SUBJECTS.map((s) => ({ value: s, label: t(`subject.${s}`) })),
          },
          {
            name: "program",
            label: t("columns.program"),
            type: "relation",
            endpoint: "/api/v1/curriculum/programs/",
          },
          {
            name: "responsible_unit",
            label: t("columns.unit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
          },
          { name: "reference_date", label: t("columns.referenceDate"), type: "date" },
          { name: "description", label: t("columns.description"), type: "textarea" },
        ]}
        rowActions={[
          {
            label: t("actions.open"),
            run: (row) => {
              setSelected(Number(row.id));
              return Promise.resolve();
            },
          },
        ]}
      />
    </>
  );
}
