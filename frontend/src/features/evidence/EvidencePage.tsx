import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldOption } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

const CONFIDENTIALITY = ["internal", "restricted", "confidential"];

export default function EvidencePage() {
  const { t } = useTranslation("evidence");
  const { can } = useAccess();
  const format = useFormatters();
  const [refresh, setRefresh] = useState(0);
  const [uploadError, setUploadError] = useState<string | null>(null);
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
      <h1>{t("title")}</h1>
      {uploadError && (
        <p className="error" role="alert">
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
          { key: "confidentiality", label: t("columns.confidentiality") },
          { key: "version_count", label: t("columns.versions") },
          {
            key: "upload",
            label: t("columns.upload"),
            render: (row) =>
              can("evidence.add_evidenceversion") ? (
                <input
                  type="file"
                  aria-label={t("columns.upload")}
                  onChange={(event) => void upload(display(row.id), event.target.files?.[0])}
                />
              ) : null,
          },
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "description", label: t("fields.description"), type: "textarea" },
          {
            name: "responsible_unit",
            label: t("fields.responsibleUnit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
            required: true,
          },
          { name: "confidentiality", label: t("columns.confidentiality"), type: "select", options },
        ]}
      />
      <ResourceList
        title={t("sections.versions")}
        endpoint="/api/v1/evidence/versions/"
        searchable={false}
        columns={[
          { key: "item", label: t("columns.item") },
          { key: "number", label: t("columns.version") },
          { key: "original_filename", label: t("columns.file") },
          { key: "verification_status", label: t("columns.status") },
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
            label: t("actions.verify"),
            visible: (row) =>
              row.verification_status === "unverified" && can("evidence.verify_evidenceversion"),
            run: (row) =>
              apiRequest(`/api/v1/evidence/versions/${display(row.id)}/verify/`, {
                method: "POST",
                body: { approve: true },
              }),
          },
        ]}
      />
    </>
  );
}
