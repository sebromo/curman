import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, PageHeader, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useApiData } from "@/shared/api/useApiData";

import ReportEditor from "./ReportEditor";
import TableEditor from "./TableEditor";
import ViewBuilder from "./ViewBuilder";
import { useInstitutionRelations } from "@/shared/institution/relations";

type Snapshot = components["schemas"]["Snapshot"];
type TableView = components["schemas"]["TableView"];

const BASE = "/api/v1/master-tables/";
const TYPES = ["text", "integer", "decimal", "date", "boolean", "choice"] as const;

function SelectedTable({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { t } = useTranslation("masterTables");
  const { data, error, reload } = useApiData<Snapshot>(
    `${BASE}tables/${String(id)}/`,
    t("errors.load"),
  );
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  return (
    <TableEditor
      snapshot={data}
      onChanged={() => {
        reload();
        onChanged();
      }}
    />
  );
}

function SelectedView({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { t } = useTranslation("masterTables");
  const { can } = useAccess();
  const { data, error } = useApiData<TableView>(`${BASE}views/${String(id)}/`, t("errors.load"));
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  return (
    <ViewBuilder
      view={data}
      onSaved={onChanged}
      canChart={can("master_tables.add_tablechart")}
      canFeed={can("master_tables.add_tableindicatorfeed")}
    />
  );
}

export default function MasterTablesPage() {
  const { t } = useTranslation("masterTables");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [params, setParams] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const definitionId = Number(params.get("definition")) || null;
  const tableId = Number(params.get("table")) || null;
  const viewId = Number(params.get("view")) || null;
  const reportId = Number(params.get("report")) || null;
  const bump = () => setRefresh((n) => n + 1);
  const post = (path: string, body: unknown = {}) =>
    apiRequest(path, { method: "POST", body }).finally(bump);
  const openWith = (key: string) => (row: Row) => {
    const next = new URLSearchParams(params);
    next.set(key, display(row.id));
    setParams(next);
    return Promise.resolve();
  };
  const statusTag = (group: string) => (row: Row) => (
    <StatusTag status={display(row.status)} label={t(`enums.${group}.${display(row.status)}`)} />
  );

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <Notice kind="info">{t("validationNotice")}</Notice>
      <ResourceList
        title={t("sections.formats")}
        endpoint={`${BASE}definitions/`}
        createPermission="master_tables.add_mastertabledefinition"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "code", label: t("fields.code") },
          { key: "version", label: t("fields.version") },
          { key: "name", label: t("fields.name") },
          { key: "status", label: t("fields.status"), render: statusTag("definition") },
          { key: "responsible_unit_label", label: t("fields.unit") },
        ]}
        fields={[
          { name: "code", label: t("fields.code"), type: "text", required: true },
          { name: "name", label: t("fields.name"), type: "text", required: true },
          { name: "purpose", label: t("fields.purpose"), type: "textarea" },
          {
            name: "source_reference",
            label: t("fields.sourceReference"),
            type: "textarea",
            helperText: t("help.sourceReference"),
          },
          { name: "data_sources", label: t("fields.dataSources"), type: "textarea" },
          {
            name: "requires_approval",
            label: t("fields.requiresApproval"),
            type: "checkbox",
            checkedByDefault: true,
            helperText: t("help.requiresApproval"),
          },
          relations.unit({ name: "responsible_unit", label: t("fields.unit"), required: true }),
        ]}
        rowActions={[
          { label: t("actions.columns"), run: openWith("definition") },
          {
            label: t("actions.publish"),
            visible: (row) =>
              row.status === "draft" && can("master_tables.publish_mastertabledefinition"),
            confirm: () => t("confirm.publish"),
            run: (row) => post(`${BASE}definitions/${display(row.id)}/publish/`),
          },
          {
            label: t("actions.newVersion"),
            visible: (row) =>
              row.status === "published" && can("master_tables.change_mastertabledefinition"),
            confirm: () => t("confirm.newVersion"),
            run: (row) => post(`${BASE}definitions/${display(row.id)}/new-version/`),
          },
        ]}
      />
      {definitionId !== null && (
        <ResourceList
          title={t("sections.columns")}
          description={t("help.columns")}
          endpoint={`${BASE}columns/?definition=${String(definitionId)}`}
          createPermission="master_tables.change_mastertabledefinition"
          fixedValues={{ definition: definitionId }}
          refreshKey={refresh}
          columns={[
            { key: "position", label: t("fields.position") },
            { key: "code", label: t("fields.code") },
            { key: "label", label: t("fields.label") },
            {
              key: "data_type",
              label: t("fields.type"),
              render: (row) => t(`enums.type.${display(row.data_type)}`),
            },
            { key: "required", label: t("fields.required") },
            { key: "is_key", label: t("fields.isKey") },
          ]}
          fields={[
            { name: "code", label: t("fields.code"), type: "text", required: true },
            { name: "label", label: t("fields.label"), type: "text", required: true },
            {
              name: "data_type",
              label: t("fields.type"),
              type: "select",
              required: true,
              options: TYPES.map((v) => ({ value: v, label: t(`enums.type.${v}`) })),
            },
            { name: "required", label: t("fields.required"), type: "checkbox" },
            { name: "is_key", label: t("fields.isKey"), type: "checkbox" },
            { name: "min_value", label: t("fields.min"), type: "number" },
            { name: "max_value", label: t("fields.max"), type: "number" },
            { name: "position", label: t("fields.position"), type: "number" },
            { name: "help_text", label: t("fields.help"), type: "text" },
          ]}
          rowActions={[
            {
              label: t("actions.setChoices"),
              visible: (row) => row.data_type === "choice",
              input: {
                label: t("fields.choices"),
                type: "textarea",
                required: true,
                helperText: t("help.choices"),
              },
              run: (row, raw) =>
                apiRequest(`${BASE}columns/${display(row.id)}/`, {
                  method: "PATCH",
                  body: {
                    choices: raw
                      .split("\n")
                      .map((v) => v.trim())
                      .filter(Boolean),
                  },
                }).finally(bump),
            },
            {
              label: t("actions.delete"),
              danger: true,
              confirm: () => t("confirm.deleteColumn"),
              run: (row) =>
                apiRequest(`${BASE}columns/${display(row.id)}/`, { method: "DELETE" }).finally(
                  bump,
                ),
            },
          ]}
        />
      )}
      <ResourceList
        title={t("sections.tables")}
        endpoint={`${BASE}tables/`}
        createPermission="master_tables.add_mastertablesnapshot"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "definition_label", label: t("fields.format") },
          { key: "period", label: t("fields.period") },
          { key: "unit_label", label: t("fields.unit") },
          { key: "row_count", label: t("fields.rows") },
          {
            key: "status",
            label: t("fields.status"),
            // Finalized by whoever submitted it (no review) reads differently from approved.
            render: (row) =>
              row.status === "approved" && row.reviewed === false ? (
                <StatusTag status="approved" label={t("enums.snapshot.finalized")} />
              ) : (
                statusTag("snapshot")(row)
              ),
          },
          { key: "approved_by_username", label: t("fields.approvedBy") },
        ]}
        fields={[
          {
            name: "definition",
            label: t("fields.format"),
            type: "relation",
            endpoint: `${BASE}definitions/?status=published`,
            required: true,
          },
          { name: "period", label: t("fields.period"), type: "text", required: true },
          relations.unit({ name: "unit", label: t("fields.unit"), required: true }),
          { name: "notes", label: t("fields.notes"), type: "textarea" },
        ]}
        rowActions={[
          { label: t("actions.open"), run: openWith("table") },
          {
            label: t("actions.submit"),
            visible: (row) =>
              row.status === "draft" &&
              row.requires_approval !== false &&
              can("master_tables.change_mastertablesnapshot"),
            confirm: () => t("confirm.submit"),
            run: (row) => post(`${BASE}tables/${display(row.id)}/submit/`),
          },
          {
            label: t("actions.finalize"),
            visible: (row) =>
              row.status === "draft" &&
              row.requires_approval === false &&
              can("master_tables.change_mastertablesnapshot"),
            confirm: () => t("confirm.finalize"),
            run: (row) => post(`${BASE}tables/${display(row.id)}/submit/`),
          },
          {
            label: t("actions.approve"),
            visible: (row) =>
              row.status === "submitted" && can("master_tables.approve_mastertablesnapshot"),
            confirm: () => t("confirm.approve"),
            run: (row) => post(`${BASE}tables/${display(row.id)}/review/`, { approve: true }),
          },
          {
            label: t("actions.return"),
            danger: true,
            visible: (row) =>
              row.status === "submitted" && can("master_tables.approve_mastertablesnapshot"),
            input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
            run: (row, notes) =>
              post(`${BASE}tables/${display(row.id)}/review/`, { approve: false, notes }),
          },
        ]}
      />
      {tableId !== null && <SelectedTable key={tableId} id={tableId} onChanged={bump} />}
      <ResourceList
        title={t("sections.views")}
        description={t("views.help")}
        endpoint={`${BASE}views/`}
        createPermission="master_tables.add_tableview"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "name", label: t("fields.name") },
          { key: "definition_label", label: t("fields.format") },
          { key: "updated_at", label: t("fields.updated") },
        ]}
        fields={[
          {
            name: "definition",
            label: t("fields.format"),
            type: "relation",
            endpoint: `${BASE}definitions/?status=published`,
            required: true,
          },
          { name: "name", label: t("fields.name"), type: "text", required: true },
          { name: "description", label: t("fields.purpose"), type: "textarea" },
        ]}
        rowActions={[
          { label: t("actions.open"), run: openWith("view") },
          {
            label: t("actions.copyToVersion"),
            // A newer version of the format was published: its tables need their own view.
            visible: (row) =>
              row.definition_status === "retired" && can("master_tables.add_tableview"),
            confirm: () => t("confirm.copyToVersion"),
            run: (row) => post(`${BASE}views/${display(row.id)}/copy-to-version/`),
          },
        ]}
      />
      {viewId !== null && <SelectedView key={viewId} id={viewId} onChanged={bump} />}
      <ResourceList
        title={t("sections.reports")}
        description={t("reports.help")}
        endpoint={`${BASE}reports/?is_active=true`}
        createPermission="master_tables.add_datasetreport"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "title", label: t("reports.title") },
          { key: "responsible_unit_label", label: t("fields.unit") },
          { key: "updated_at", label: t("fields.updated") },
        ]}
        fields={[
          { name: "title", label: t("reports.title"), type: "text", required: true },
          { name: "description", label: t("fields.purpose"), type: "textarea" },
          relations.unit({ name: "responsible_unit", label: t("fields.unit"), required: true }),
        ]}
        rowActions={[{ label: t("actions.open"), run: openWith("report") }]}
      />
      {reportId !== null && (
        <ReportEditor
          key={reportId}
          reportId={reportId}
          canEdit={can("master_tables.change_datasetreport")}
          canIssue={can("master_tables.issue_datasetreport")}
        />
      )}
    </>
  );
}
