import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";

import ApplicabilityPanel from "./ApplicabilityPanel";
import {
  BASE,
  CHANGE_VERSION_PERMISSION,
  OFFICIAL_PERMISSION,
  PUBLISH_PERMISSION,
  VALIDATE_PERMISSION,
  VERIFICATION_STATUSES,
} from "./api";
import type { VerifyTarget } from "./api";
import {
  DecisionForm,
  InstrumentDetail,
  VerificationBadge,
  VersionStructure,
  verify,
} from "./components";
import { PageHeader, StatusTag } from "@/design-system";

const DOCUMENT_TYPES = [
  "law",
  "decree",
  "resolution",
  "agreement",
  "circular",
  "guideline",
  "other",
] as const;
const LEGAL_STATUSES = ["unverified", "in_force", "superseded", "repealed"] as const;

type Decision =
  | { kind: "verify"; target: VerifyTarget; id: number; label: string }
  | { kind: "return"; id: number; label: string };

const rowId = (row: Row) => Number(display(row.id));
const text = (value: unknown) => (typeof value === "string" ? value : "");

export default function RegulatoryPage() {
  const { t } = useTranslation("regulatory");
  const { can } = useAccess();
  const format = useFormatters();
  const [refresh, setRefresh] = useState(0);
  const [instrumentId, setInstrumentId] = useState<number | null>(null);
  const [version, setVersion] = useState<{ id: number; label: string; draft: boolean } | null>(
    null,
  );
  const [decision, setDecision] = useState<Decision | null>(null);

  const canValidate = can(VALIDATE_PERMISSION);
  const allowedStatuses = VERIFICATION_STATUSES.filter(
    (status) => status !== "officially_verified" || can(OFFICIAL_PERMISSION),
  );
  const reload = () => setRefresh((n) => n + 1);
  const enumCell = (group: string, key: string) => (row: Row) =>
    t(`enums.${group}.${text(row[key])}`, text(row[key]));
  const statusCell = (group: string, key: string) => (row: Row) => (
    <StatusTag status={text(row[key])} label={enumCell(group, key)(row)} />
  );
  const dayCell = (key: string) => (row: Row) => {
    const value = text(row[key]);
    return value ? format.day(value) : "";
  };
  const badgeCell = (row: Row) => <VerificationBadge status={text(row.verification_status)} />;
  const askVerify = (target: VerifyTarget, labelKey: string) => ({
    label: t("actions.validate"),
    visible: () => canValidate,
    run: (row: Row) => {
      setDecision({ kind: "verify", target, id: rowId(row), label: text(row[labelKey]) });
      return Promise.resolve();
    },
  });
  const post = (path: string) => apiRequest(path, { method: "POST" });

  return (
    <>
      <PageHeader title={t("title")} />
      <p className="cm-warning" role="note">
        {t("disclaimer")}
      </p>

      {decision && (
        <DecisionForm
          title={
            decision.kind === "verify"
              ? t("decision.verifyTitle", { record: decision.label })
              : t("decision.returnTitle", { record: decision.label })
          }
          withStatus={decision.kind === "verify"}
          statuses={allowedStatuses}
          submitLabel={decision.kind === "verify" ? t("actions.validate") : t("actions.return")}
          onSubmit={(notes, status) =>
            decision.kind === "verify"
              ? verify(decision.target, decision.id, status, notes)
              : apiRequest(`${BASE}/versions/${String(decision.id)}/return-to-draft/`, {
                  method: "POST",
                  body: { notes },
                })
          }
          onClose={() => {
            setDecision(null);
            reload();
          }}
        />
      )}

      {instrumentId !== null && (
        <InstrumentDetail id={instrumentId} onClose={() => setInstrumentId(null)} />
      )}
      {version && (
        <VersionStructure
          versionId={version.id}
          title={version.label}
          editable={version.draft && canValidate}
          refreshKey={refresh}
          onValidate={(node) =>
            setDecision({ kind: "verify", target: "node", id: node.id, label: node.code })
          }
          onClose={() => setVersion(null)}
        />
      )}

      <ResourceList
        title={t("sections.instruments")}
        endpoint={`${BASE}/instruments/`}
        refreshKey={refresh}
        createPermission="regulatory_framework.add_regulatoryinstrument"
        fields={[
          {
            name: "issuing_authority",
            label: t("columns.authority"),
            type: "text",
            required: true,
          },
          {
            name: "document_type",
            label: t("columns.documentType"),
            type: "select",
            required: true,
            options: DOCUMENT_TYPES.map((value) => ({
              value,
              label: t(`enums.documentType.${value}`),
            })),
          },
          { name: "number", label: t("columns.number"), type: "text" },
          { name: "year", label: t("columns.year"), type: "number" },
          { name: "official_name", label: t("columns.officialName"), type: "text", required: true },
          { name: "issue_date", label: t("columns.issueDate"), type: "date" },
          { name: "effective_from", label: t("columns.effectiveFrom"), type: "date" },
          { name: "effective_until", label: t("columns.effectiveUntil"), type: "date" },
          {
            name: "legal_status",
            label: t("columns.legalStatus"),
            type: "select",
            options: LEGAL_STATUSES.map((value) => ({
              value,
              label: t(`enums.legalStatus.${value}`),
            })),
          },
          { name: "source_url", label: t("columns.sourceUrl"), type: "text" },
          { name: "provenance_notes", label: t("columns.provenance"), type: "textarea" },
        ]}
        columns={[
          { key: "citation", label: t("columns.citation") },
          { key: "official_name", label: t("columns.officialName") },
          {
            key: "legal_status",
            label: t("columns.legalStatus"),
            render: statusCell("legalStatus", "legal_status"),
          },
          { key: "verification_status", label: t("columns.verification"), render: badgeCell },
        ]}
        rowActions={[
          {
            label: t("actions.details"),
            run: (row) => {
              setInstrumentId(rowId(row));
              return Promise.resolve();
            },
          },
          askVerify("instrument", "citation"),
        ]}
      />

      <ResourceList
        title={t("sections.versions")}
        endpoint={`${BASE}/versions/`}
        refreshKey={refresh}
        columns={[
          { key: "framework_name", label: t("columns.framework") },
          { key: "label", label: t("columns.version") },
          { key: "status", label: t("columns.status"), render: statusCell("status", "status") },
          { key: "verification_status", label: t("columns.verification"), render: badgeCell },
          {
            key: "effective_from",
            label: t("columns.effectiveFrom"),
            render: dayCell("effective_from"),
          },
          {
            key: "publication_blockers",
            label: t("columns.readiness"),
            render: (row) => {
              const blockers = Array.isArray(row.publication_blockers)
                ? row.publication_blockers.filter((b): b is string => typeof b === "string")
                : [];
              if (row.status !== "draft" && row.status !== "in_review") return "";
              return blockers.length === 0 ? (
                t("columns.ready")
              ) : (
                <ul className="cm-blockers">
                  {blockers.map((blocker) => (
                    <li key={blocker}>{blocker}</li>
                  ))}
                </ul>
              );
            },
          },
          {
            key: "pending_node_count",
            label: t("columns.pendingNodes"),
            render: (row) =>
              t("columns.pendingOf", {
                pending: display(row.pending_node_count),
                total: display(row.node_count),
              }),
          },
        ]}
        rowActions={[
          {
            label: t("actions.structure"),
            run: (row) => {
              setVersion({ id: rowId(row), label: text(row.label), draft: row.status === "draft" });
              return Promise.resolve();
            },
          },
          {
            ...askVerify("version", "label"),
            visible: (row) =>
              canValidate && row.status !== "published" && row.status !== "superseded",
          },
          {
            label: t("actions.submit"),
            visible: (row) => row.status === "draft" && can(CHANGE_VERSION_PERMISSION),
            run: (row) => post(`${BASE}/versions/${String(rowId(row))}/submit/`),
          },
          {
            label: t("actions.return"),
            visible: (row) => row.status === "in_review" && can(CHANGE_VERSION_PERMISSION),
            run: (row) => {
              setDecision({ kind: "return", id: rowId(row), label: text(row.label) });
              return Promise.resolve();
            },
          },
          {
            label: t("actions.publish"),
            visible: (row) => row.status === "in_review" && can(PUBLISH_PERMISSION),
            run: (row) => post(`${BASE}/versions/${String(rowId(row))}/publish/`),
          },
        ]}
      />

      <ApplicabilityPanel />

      <ResourceList
        title={t("sections.rules")}
        endpoint={`${BASE}/rules/`}
        refreshKey={refresh}
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "version_label", label: t("columns.version") },
          {
            key: "subject_kind",
            label: t("columns.subject"),
            render: enumCell("subject", "subject_kind"),
          },
          { key: "applies_from", label: t("columns.appliesFrom"), render: dayCell("applies_from") },
          {
            key: "applies_until",
            label: t("columns.appliesUntil"),
            render: dayCell("applies_until"),
          },
          { key: "effect", label: t("columns.effect"), render: enumCell("effect", "effect") },
          { key: "basis", label: t("columns.basis"), render: enumCell("basis", "basis") },
          { key: "verification_status", label: t("columns.verification"), render: badgeCell },
          { key: "is_active", label: t("columns.active") },
        ]}
        rowActions={[askVerify("rule", "code")]}
      />

      <ResourceList
        title={t("sections.resolutions")}
        endpoint={`${BASE}/resolutions/`}
        refreshKey={refresh}
        columns={[
          { key: "process_type_code", label: t("columns.processType") },
          {
            key: "reference_date",
            label: t("columns.referenceDate"),
            render: dayCell("reference_date"),
          },
          { key: "subject_reference", label: t("columns.subjectReference") },
          {
            key: "outcome",
            label: t("columns.outcome"),
            render: enumCell("outcome", "outcome"),
          },
          { key: "version_label", label: t("columns.version") },
          {
            key: "provisional",
            label: t("columns.provisional"),
            render: (row) => (row.provisional ? t("columns.yes") : ""),
          },
          { key: "recorded_by_username", label: t("columns.recordedBy") },
          {
            key: "recorded_at",
            label: t("columns.recordedAt"),
            render: (row) => (text(row.recorded_at) ? format.dateTime(text(row.recorded_at)) : ""),
          },
        ]}
      />

      <ResourceList
        title={t("sections.imports")}
        endpoint={`${BASE}/imports/`}
        searchable={false}
        refreshKey={refresh}
        columns={[
          { key: "dataset_code", label: t("columns.dataset") },
          { key: "dataset_version", label: t("columns.version") },
          {
            key: "status",
            label: t("columns.status"),
            render: statusCell("importStatus", "status"),
          },
          { key: "imported_by_username", label: t("columns.importedBy") },
          {
            key: "imported_at",
            label: t("columns.importedAt"),
            render: (row) => (text(row.imported_at) ? format.dateTime(text(row.imported_at)) : ""),
          },
        ]}
      />
    </>
  );
}
