import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import ResourceList, { display } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { KINDS, QUALITY } from "./api";
import ProcessDetail from "./ProcessDetail";
import ProcessCreateWizard from "./ProcessCreateWizard";
import { PageHeader, StatusTag } from "@/design-system";

export default function QualityPage() {
  const { t } = useTranslation("quality");
  const { can } = useAccess();
  const format = useFormatters();
  const [kind, setKind] = useState<(typeof KINDS)[number]>("self_evaluation");
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [listRefresh, setListRefresh] = useState(0);

  return (
    <>
      <PageHeader title={t("title")} description={t("intro")} />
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
      {can("quality_processes.add_qualityprocess") && (
        <div className="form-actions">
          <button type="button" onClick={() => setCreating((current) => !current)}>
            {t("wizard.title")}
          </button>
        </div>
      )}
      {creating && (
        <ProcessCreateWizard
          key={kind}
          kind={kind}
          onCancel={() => setCreating(false)}
          onCreated={(id) => {
            setCreating(false);
            setSelected(id);
            setListRefresh((current) => current + 1);
          }}
        />
      )}
      {selected !== null && <ProcessDetail id={selected} onClose={() => setSelected(null)} />}
      <ResourceList
        key={`${kind}-${listRefresh}`}
        title={t(`kind.${kind}`)}
        endpoint={`${QUALITY}/processes/?kind=${kind}`}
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
            render: (row) => (
              <StatusTag status={display(row.status)} label={t(`status.${display(row.status)}`)} />
            ),
          },
          { key: "framework_version_label", label: t("columns.version") },
          {
            key: "reference_date",
            label: t("columns.referenceDate"),
            render: (row) => (row.reference_date ? format.day(display(row.reference_date)) : ""),
          },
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
