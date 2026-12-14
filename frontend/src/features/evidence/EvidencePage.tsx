import { FileUploaderButton } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldOption } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import ReviewPanel from "./ReviewPanel";
import UsagesPanel from "./UsagesPanel";
import { PageHeader, StatusTag } from "@/design-system";
import { useInstitutionRelations } from "@/shared/institution/relations";

const CONFIDENTIALITY = ["internal", "restricted", "confidential"];

export default function EvidencePage() {
  const { t } = useTranslation("evidence");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const format = useFormatters();
  const [refresh, setRefresh] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [review, setReview] = useState<{ id: number; label: string } | null>(null);
  const [usages, setUsages] = useState<{ id: number; label: string } | null>(null);
  const options: FieldOption[] = CONFIDENTIALITY.map((value) => ({
    value,
    label: t(`enums.confidentiality.${value}`),
  }));

  async function upload(itemId: string, file: File | undefined) {
    if (!file) return;
    setUploadError(null);
    const body = new FormData();
    body.append("file", file);
    try {
      await apiRequest(`/api/v1/evidence/items/${itemId}/upload/`, { method: "POST", body });
      setRefresh((n) => n + 1);
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : t("uploadFailed"));
    }
  }

  return (
    <>
      <PageHeader title={t("title")} />
      {uploadError && (
        <p className="cm-error" role="alert">
          {uploadError}
        </p>
      )}
      <ResourceList
        title={t("sections.items")}
        endpoint="/api/v1/evidence/items/"
        createPermission="evidence.add_evidenceitem"
        refreshKey={refresh}
        columns={[
          { key: "name", label: t("columns.name") },
          { key: "category_label", label: t("columns.category") },
          {
            key: "confidentiality",
            label: t("columns.confidentiality"),
            render: (row) => t(`enums.confidentiality.${display(row.confidentiality)}`),
          },
          {
            key: "valid_until",
            label: t("columns.validUntil"),
            render: (row) =>
              row.valid_until ? (
                <>
                  {format.date(display(row.valid_until))}
                  {row.is_expired === true && <strong> {t("expired")}</strong>}
                </>
              ) : null,
          },
          { key: "version_count", label: t("columns.versions") },
          {
            key: "upload",
            label: t("columns.upload"),
            render: (row) =>
              can("evidence.add_evidenceversion") ? (
                <FileUploaderButton
                  id={`evidence-upload-${display(row.id)}`}
                  labelText={t("columns.upload")}
                  buttonKind="tertiary"
                  size="sm"
                  disableLabelChanges
                  onChange={(event) => void upload(display(row.id), event.target.files?.[0])}
                />
              ) : null,
          },
        ]}
        rowActions={[
          {
            label: t("actions.usages"),
            run: (row) => {
              setUsages({ id: Number(row.id), label: display(row.name) });
              return Promise.resolve();
            },
          },
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "description", label: t("fields.description"), type: "textarea" },
          {
            name: "category",
            label: t("columns.category"),
            type: "relation",
            endpoint: "/api/v1/evidence/categories/?is_active=true",
            optionLabel: "name",
          },
          { name: "valid_from", label: t("fields.validFrom"), type: "date" },
          { name: "valid_until", label: t("columns.validUntil"), type: "date" },
          relations.unit({
            name: "responsible_unit",
            label: t("fields.responsibleUnit"),
            required: true,
          }),
          { name: "confidentiality", label: t("columns.confidentiality"), type: "select", options },
        ]}
      />
      {usages && (
        <UsagesPanel itemId={usages.id} label={usages.label} onClose={() => setUsages(null)} />
      )}
      <ResourceList
        title={t("sections.versions")}
        endpoint="/api/v1/evidence/versions/"
        refreshKey={refresh}
        searchable={false}
        columns={[
          { key: "item_name", label: t("columns.item") },
          { key: "number", label: t("columns.version") },
          { key: "original_filename", label: t("columns.file") },
          {
            key: "verification_status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.verification_status)}
                label={t(`enums.status.${display(row.verification_status)}`)}
              />
            ),
          },
          {
            key: "uploaded_at",
            label: t("columns.uploadedAt"),
            render: (row) => format.dateTime(display(row.uploaded_at)),
          },
          {
            key: "download",
            label: t("columns.download"),
            render: (row) => (
              <a href={`/api/v1/evidence/versions/${display(row.id)}/download/`}>
                {t("actions.download")}
              </a>
            ),
          },
        ]}
        rowActions={[
          {
            label: t("actions.review"),
            run: (row) => {
              setReview({
                id: Number(row.id),
                label: `${display(row.original_filename)} v${display(row.number)}`,
              });
              return Promise.resolve();
            },
          },
        ]}
      />
      {review && (
        <ReviewPanel
          versionId={review.id}
          label={review.label}
          canVerify={can("evidence.verify_evidenceversion")}
          onDone={() => setRefresh((n) => n + 1)}
          onClose={() => setReview(null)}
        />
      )}
      {can("evidence.add_evidencecategory") && (
        <ResourceList
          title={t("sections.categories")}
          endpoint="/api/v1/evidence/categories/"
          createPermission="evidence.add_evidencecategory"
          columns={[
            { key: "code", label: t("columns.code") },
            { key: "name", label: t("columns.name") },
            {
              key: "is_active",
              label: t("columns.active"),
              render: (row) => (row.is_active === true ? t("yes") : t("no")),
            },
          ]}
          fields={[
            { name: "code", label: t("columns.code"), type: "text", required: true },
            { name: "name", label: t("columns.name"), type: "text", required: true },
            { name: "name_en", label: t("fields.nameEn"), type: "text" },
            { name: "description", label: t("fields.description"), type: "textarea" },
          ]}
          rowActions={[
            {
              label: t("actions.deactivate"),
              visible: (row) => row.is_active === true,
              run: (row) =>
                apiRequest(`/api/v1/evidence/categories/${display(row.id)}/`, {
                  method: "PATCH",
                  body: { is_active: false },
                }),
            },
          ]}
        />
      )}
    </>
  );
}
