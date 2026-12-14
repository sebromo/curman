import { Button, ContentSwitcher, Switch, Tab, TabList, Tabs } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { KINDS, QUALITY } from "./api";
import ProcessDetail from "./ProcessDetail";
import ProcessCreateWizard from "./ProcessCreateWizard";
import RetentionRules from "./RetentionRules";
import { PageHeader, StatusTag } from "@/design-system";

export default function QualityPage() {
  const { t } = useTranslation("quality");
  const { can } = useAccess();
  const format = useFormatters();
  const [kind, setKind] = useState<(typeof KINDS)[number]>("self_evaluation");
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [listRefresh, setListRefresh] = useState(0);
  const [archivedOnly, setArchivedOnly] = useState(false);
  const [showRetention, setShowRetention] = useState(false);

  return (
    <>
      <PageHeader title={t("title")} description={t("intro")} />
      <Tabs
        selectedIndex={KINDS.indexOf(kind)}
        onChange={({ selectedIndex }) => {
          setKind(KINDS[selectedIndex] ?? kind);
          setSelected(null);
        }}
      >
        <TabList aria-label={t("title")}>
          {KINDS.map((k) => (
            <Tab key={k}>{t(`kind.${k}`)}</Tab>
          ))}
        </TabList>
      </Tabs>
      <div className="cm-actions">
        {can("quality_processes.add_qualityprocess") && (
          <Button
            kind="tertiary"
            size="sm"
            type="button"
            onClick={() => setCreating((current) => !current)}
          >
            {t("wizard.title")}
          </Button>
        )}
        {can("quality_processes.view_retentionrule") && (
          <Button
            kind="ghost"
            size="sm"
            type="button"
            onClick={() => setShowRetention((current) => !current)}
          >
            {t("retention.title")}
          </Button>
        )}
      </div>
      {showRetention && <RetentionRules />}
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
      <ContentSwitcher
        size="sm"
        selectedIndex={archivedOnly ? 1 : 0}
        onChange={({ index }) => setArchivedOnly(index === 1)}
      >
        <Switch name="all" text={t("archive.allProcesses")} />
        <Switch name="archived" text={t("archive.archivedProcesses")} />
      </ContentSwitcher>
      <ResourceList
        key={`${kind}-${listRefresh}-${String(archivedOnly)}`}
        title={
          archivedOnly ? t("archive.archivedTitle", { kind: t(`kind.${kind}`) }) : t(`kind.${kind}`)
        }
        endpoint={`${QUALITY}/processes/?kind=${kind}${archivedOnly ? "&status=archived" : ""}`}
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
          ...(archivedOnly
            ? [
                {
                  key: "archived_at",
                  label: t("archive.archivedAt"),
                  sortable: false,
                  render: (row: Row) =>
                    row.archived_at ? format.day(display(row.archived_at)) : "",
                },
                {
                  key: "retention_until",
                  label: t("archive.retentionUntil"),
                  sortable: false,
                  render: (row: Row) =>
                    row.retention_until ? (
                      <>
                        {format.day(display(row.retention_until))}{" "}
                        {row.retention_reached === true && (
                          <StatusTag
                            status="retention"
                            tone="warning"
                            label={t("archive.reached")}
                          />
                        )}
                      </>
                    ) : (
                      t("archive.noRule")
                    ),
                },
              ]
            : [
                {
                  key: "reference_date",
                  label: t("columns.referenceDate"),
                  render: (row: Row) =>
                    row.reference_date ? format.day(display(row.reference_date)) : "",
                },
              ]),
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
