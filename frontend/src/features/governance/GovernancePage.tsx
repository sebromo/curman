import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { PageHeader, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";

import MeetingDetail from "./MeetingDetail";
import { useInstitutionRelations } from "@/shared/institution/relations";

const MEETINGS = "/api/v1/governance/meetings/";
const COMMITMENTS = "/api/v1/governance/commitments/";

export default function GovernancePage() {
  const { t } = useTranslation("governance");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [params, setParams] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const selected = Number(params.get("meeting")) || null;
  const bump = () => setRefresh((n) => n + 1);
  const post = (path: string, body: unknown = {}) =>
    apiRequest(path, { method: "POST", body }).finally(bump);
  const select = (row: Row) => {
    setParams({ meeting: display(row.id) });
    return Promise.resolve();
  };

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <ResourceList
        title={t("sections.meetings")}
        endpoint={MEETINGS}
        createPermission="governance.add_meeting"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "title", label: t("fields.title") },
          { key: "committee_label", label: t("fields.committee") },
          { key: "scheduled_start", label: t("fields.start") },
          {
            key: "status",
            label: t("fields.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.meeting.${display(row.status)}`)}
              />
            ),
          },
          {
            key: "minutes_status",
            label: t("fields.minutesStatus"),
            render: (row) => t(`enums.minutes.${display(row.minutes_status)}`),
          },
        ]}
        fields={[
          relations.committee({ name: "committee", label: t("fields.committee"), required: true }),
          {
            name: "process",
            label: t("fields.process"),
            type: "relation",
            endpoint: "/api/v1/quality/processes/",
            helperText: t("help.process"),
          },
          { name: "title", label: t("fields.title"), type: "text", required: true },
          {
            name: "scheduled_start",
            label: t("fields.start"),
            type: "datetime-local",
            required: true,
          },
          { name: "scheduled_end", label: t("fields.end"), type: "datetime-local" },
          { name: "location", label: t("fields.location"), type: "text" },
        ]}
        rowActions={[
          { label: t("actions.open"), run: select },
          {
            label: t("actions.markHeld"),
            visible: (row) => row.status === "scheduled" && can("governance.change_meeting"),
            confirm: () => t("confirm.held"),
            run: (row) => post(`${MEETINGS}${display(row.id)}/status/`, { status: "held" }),
          },
          {
            label: t("actions.cancel"),
            danger: true,
            visible: (row) => row.status === "scheduled" && can("governance.change_meeting"),
            input: { label: t("fields.reason"), required: true, type: "textarea" },
            run: (row, reason) =>
              post(`${MEETINGS}${display(row.id)}/status/`, { status: "cancelled", reason }),
          },
        ]}
      />
      {selected !== null && <MeetingDetail key={selected} id={selected} onChanged={bump} />}
      <ResourceList
        title={t("sections.myCommitments")}
        endpoint={`${COMMITMENTS}?mine=true`}
        refreshKey={refresh}
        columns={[
          { key: "description", label: t("fields.commitment") },
          { key: "meeting_title", label: t("fields.meeting") },
          { key: "due_date", label: t("fields.dueDate") },
          {
            key: "status",
            label: t("fields.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.commitment.${display(row.status)}`)}
              />
            ),
          },
        ]}
        rowActions={[
          {
            label: t("actions.start"),
            visible: (row) => row.status === "open",
            run: (row) =>
              post(`${COMMITMENTS}${display(row.id)}/status/`, { status: "in_progress" }),
          },
          {
            label: t("actions.complete"),
            visible: (row) => row.status === "open" || row.status === "in_progress",
            input: { label: t("fields.completionNotes"), required: true, type: "textarea" },
            run: (row, notes) =>
              post(`${COMMITMENTS}${display(row.id)}/status/`, { status: "done", notes }),
          },
          {
            label: t("actions.toActivity"),
            visible: (row) => !row.activity && can("quality_processes.add_processactivity"),
            confirm: () => t("confirm.toActivity"),
            run: (row) => post(`${COMMITMENTS}${display(row.id)}/to-activity/`),
          },
        ]}
      />
    </>
  );
}
