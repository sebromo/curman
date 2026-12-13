import { Button } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, PageHeader, Section, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useApiData } from "@/shared/api/useApiData";

import QuestionEditor from "./QuestionEditor";
import SurveyResults from "./SurveyResults";
import { useInstitutionRelations } from "@/shared/institution/relations";

type Version = components["schemas"]["SurveyVersion"];

const SURVEYS = "/api/v1/surveys/surveys/";
const VERSIONS = "/api/v1/surveys/versions/";

function VersionPanel({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { t } = useTranslation("surveys");
  const { can } = useAccess();
  const { data, error, reload } = useApiData<Version>(
    `${VERSIONS}${String(id)}/`,
    t("errors.load"),
  );
  const [showResults, setShowResults] = useState(false);
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  const refresh = () => {
    reload();
    onChanged();
  };
  return (
    <Section
      title={t("version.title", { survey: data.survey_title, number: data.number })}
      level={2}
      actions={
        data.status !== "draft" && can("surveys.view_response") ? (
          <Button kind="tertiary" size="md" onClick={() => setShowResults(!showResults)}>
            {showResults ? t("actions.hideResults") : t("actions.showResults")}
          </Button>
        ) : undefined
      }
    >
      <p>
        <StatusTag status={data.status} label={t(`enums.versionStatus.${data.status}`)} />{" "}
        {data.anonymous ? t("version.anonymous") : t("version.identified")} ·{" "}
        {t("version.minGroup", { count: data.min_group_size })} ·{" "}
        {t("version.responses", { count: data.response_count })}
      </p>
      {data.privacy_notice ? (
        <Notice kind="info" title={t("fields.privacyNotice")}>
          {data.privacy_notice}
        </Notice>
      ) : (
        <Notice kind="warning">{t("version.noPrivacy")}</Notice>
      )}
      <QuestionEditor version={data} onChanged={refresh} />
      {showResults && <SurveyResults versionId={data.id} />}
    </Section>
  );
}

export default function SurveysPage() {
  const { t } = useTranslation("surveys");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [params, setParams] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const selected = Number(params.get("version")) || null;
  const bump = () => setRefresh((n) => n + 1);
  const post = (path: string, body: unknown = {}) =>
    apiRequest(path, { method: "POST", body }).finally(bump);
  const open = (row: Row) => {
    setParams({ version: display(row.id) });
    return Promise.resolve();
  };

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <ResourceList
        title={t("sections.surveys")}
        endpoint={SURVEYS}
        createPermission="surveys.add_survey"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "code", label: t("fields.code") },
          { key: "title", label: t("fields.title") },
          { key: "unit_label", label: t("fields.unit") },
          { key: "latest_version", label: t("fields.latestVersion") },
          {
            key: "latest_status",
            label: t("fields.status"),
            render: (row) =>
              row.latest_status ? (
                <StatusTag
                  status={display(row.latest_status)}
                  label={t(`enums.versionStatus.${display(row.latest_status)}`)}
                />
              ) : null,
          },
        ]}
        fields={[
          { name: "code", label: t("fields.code"), type: "text", required: true },
          { name: "title", label: t("fields.title"), type: "text", required: true },
          { name: "purpose", label: t("fields.purpose"), type: "textarea" },
          relations.unit({ name: "responsible_unit", label: t("fields.unit"), required: true }),
        ]}
        rowActions={[
          {
            label: t("actions.newVersion"),
            visible: () => can("surveys.add_surveyversion"),
            confirm: () => t("confirm.newVersion"),
            run: (row) => post(`${SURVEYS}${display(row.id)}/new-version/`),
          },
        ]}
      />
      <ResourceList
        title={t("sections.versions")}
        endpoint={VERSIONS}
        refreshKey={refresh}
        columns={[
          { key: "survey_title", label: t("fields.survey") },
          { key: "number", label: t("fields.version") },
          {
            key: "status",
            label: t("fields.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.versionStatus.${display(row.status)}`)}
              />
            ),
          },
          { key: "anonymous", label: t("fields.anonymous") },
          { key: "response_count", label: t("fields.responses") },
          { key: "invitation_count", label: t("fields.invitations") },
        ]}
        rowActions={[
          { label: t("actions.open"), run: open },
          {
            label: t("actions.setPrivacy"),
            visible: (row) => row.status === "draft" && can("surveys.change_surveyversion"),
            input: {
              label: t("fields.privacyNotice"),
              type: "textarea",
              required: true,
              helperText: t("help.privacy"),
            },
            run: (row, privacy_notice) =>
              apiRequest(`${VERSIONS}${display(row.id)}/`, {
                method: "PATCH",
                body: { privacy_notice },
              }).finally(bump),
          },
          {
            label: t("actions.publish"),
            visible: (row) => row.status === "draft" && can("surveys.publish_surveyversion"),
            confirm: () => t("confirm.publish"),
            run: (row) => post(`${VERSIONS}${display(row.id)}/publish/`),
          },
          {
            label: t("actions.invite"),
            visible: (row) => row.status === "published" && can("surveys.change_surveyversion"),
            input: {
              label: t("fields.emails"),
              type: "textarea",
              required: true,
              helperText: t("help.emails"),
            },
            run: (row, raw) =>
              post(`${VERSIONS}${display(row.id)}/invite/`, {
                emails: raw
                  .split(/[\s,;]+/)
                  .map((e) => e.trim())
                  .filter(Boolean),
              }),
          },
          {
            label: t("actions.send"),
            visible: (row) => row.status === "published" && can("surveys.change_surveyversion"),
            confirm: () => t("confirm.send"),
            run: (row) => post(`${VERSIONS}${display(row.id)}/send/`, { reminder: false }),
          },
          {
            label: t("actions.close"),
            danger: true,
            visible: (row) => row.status === "published" && can("surveys.publish_surveyversion"),
            confirm: () => t("confirm.close"),
            run: (row) => post(`${VERSIONS}${display(row.id)}/close/`),
          },
        ]}
      />
      {selected !== null && <VersionPanel key={selected} id={selected} onChanged={bump} />}
    </>
  );
}
