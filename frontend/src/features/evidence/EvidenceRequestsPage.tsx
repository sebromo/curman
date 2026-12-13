import { Button, Select, SelectItem, TextArea } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, PageHeader, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type EvidenceRequest = components["schemas"]["EvidenceRequest"];
type RequestEvent = components["schemas"]["EvidenceRequestEvent"];
interface Page<T> {
  results: T[];
}
interface Item {
  id: number;
  name: string;
}
interface Version {
  id: number;
  number: number;
  original_filename: string;
}

const BASE = "/api/v1/evidence/";
const PRIORITIES = ["low", "medium", "high"];

function RequestDetail({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { t } = useTranslation("evidenceRequests");
  const format = useFormatters();
  const request = useApiData<EvidenceRequest>(`${BASE}requests/${String(id)}/`, t("errors.load"));
  const events = useApiData<RequestEvent[]>(
    `${BASE}requests/${String(id)}/events/`,
    t("errors.load"),
  );
  const items = useApiData<Page<Item>>(`${BASE}items/?limit=200`, t("errors.load"));
  const [item, setItem] = useState("");
  const versions = useApiData<Page<Version>>(
    item ? `${BASE}versions/?item=${item}&limit=100` : null,
    t("errors.load"),
  );
  const [version, setVersion] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (request.error) return <Notice kind="error">{request.error}</Notice>;
  if (!request.data) return <LoadingState />;
  const data = request.data;
  const canRespond = data.status === "open" || data.status === "correction_requested";

  async function respond() {
    setError(null);
    try {
      await apiRequest(`${BASE}requests/${String(id)}/respond/`, {
        method: "POST",
        body: { version: Number(version), notes },
      });
      request.reload();
      events.reload();
      onChanged();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.action"));
    }
  }

  return (
    <Section title={data.title} level={2}>
      <p>
        <StatusTag status={data.status} label={t(`enums.status.${data.status}`)} /> ·{" "}
        {data.due_date ? t("detail.due", { date: format.date(data.due_date) }) : t("detail.noDue")}
        {data.is_overdue && ` · ${t("detail.overdue")}`}
        {data.target_ref && ` · ${data.target_ref}`}
      </p>
      {data.description && <p className="cm-preformatted">{data.description}</p>}
      {data.justification && (
        <p>
          <strong>{t("fields.justification")}:</strong> {data.justification}
        </p>
      )}
      {canRespond && (
        <div className="cm-inline-form">
          <h3>{t("detail.respond")}</h3>
          <p className="cm-help">{t("help.respond")}</p>
          <Select
            id="respond-item"
            labelText={t("fields.item")}
            value={item}
            onChange={(e) => {
              setItem(e.target.value);
              setVersion("");
            }}
          >
            <SelectItem value="" text="" />
            {items.data?.results.map((i) => (
              <SelectItem key={i.id} value={String(i.id)} text={i.name} />
            ))}
          </Select>
          <Select
            id="respond-version"
            labelText={t("fields.version")}
            value={version}
            disabled={!item}
            onChange={(e) => setVersion(e.target.value)}
          >
            <SelectItem value="" text="" />
            {versions.data?.results.map((v) => (
              <SelectItem
                key={v.id}
                value={String(v.id)}
                text={`v${String(v.number)} · ${v.original_filename}`}
              />
            ))}
          </Select>
          <TextArea
            id="respond-notes"
            labelText={t("fields.notes")}
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          {error && <Notice kind="error">{error}</Notice>}
          <Button size="md" disabled={!version} onClick={() => void respond()}>
            {t("actions.respond")}
          </Button>
        </div>
      )}
      <h3>{t("detail.history")}</h3>
      <ol className="cm-timeline">
        {(events.data ?? []).map((e) => (
          <li key={e.id}>
            <strong>{t(`enums.event.${e.action}`)}</strong> · {e.actor_username} ·{" "}
            {format.dateTime(e.occurred_at)}
            {e.version_number !== null && ` · v${String(e.version_number)}`}
            {e.notes && <p>{e.notes}</p>}
          </li>
        ))}
      </ol>
    </Section>
  );
}

export default function EvidenceRequestsPage() {
  const { t } = useTranslation("evidenceRequests");
  const { can } = useAccess();
  const [params, setParams] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const [mine, setMine] = useState(params.get("mine") === "true");
  const selected = Number(params.get("request")) || null;
  const bump = () => setRefresh((n) => n + 1);
  const post = (path: string, body: unknown = {}) =>
    apiRequest(path, { method: "POST", body }).finally(bump);
  const open = (row: Row) => {
    setParams({ request: display(row.id) });
    return Promise.resolve();
  };

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Button kind="tertiary" size="md" onClick={() => setMine(!mine)}>
            {mine ? t("actions.showAll") : t("actions.showMine")}
          </Button>
        }
      />
      <ResourceList
        title={mine ? t("sections.mine") : t("sections.all")}
        endpoint={`${BASE}requests/${mine ? "?mine=true" : ""}`}
        createPermission="evidence.add_evidencerequest"
        refreshKey={refresh}
        searchable
        columns={[
          { key: "title", label: t("fields.title") },
          { key: "requested_from_label", label: t("fields.requestedFrom") },
          { key: "unit_label", label: t("fields.unit") },
          { key: "due_date", label: t("fields.dueDate") },
          {
            key: "priority",
            label: t("fields.priority"),
            render: (row) => t(`enums.priority.${display(row.priority)}`),
          },
          {
            key: "status",
            label: t("fields.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.status.${display(row.status)}`)}
              />
            ),
          },
        ]}
        fields={[
          { name: "title", label: t("fields.title"), type: "text", required: true },
          { name: "description", label: t("fields.description"), type: "textarea", required: true },
          { name: "justification", label: t("fields.justification"), type: "textarea" },
          {
            name: "responsible_unit",
            label: t("fields.unit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
            required: true,
          },
          {
            name: "requested_from",
            label: t("fields.requestedFrom"),
            type: "relation",
            endpoint: "/api/v1/organization/people/",
            optionLabel: "full_name",
          },
          { name: "due_date", label: t("fields.dueDate"), type: "date", required: true },
          {
            name: "priority",
            label: t("fields.priority"),
            type: "select",
            options: PRIORITIES.map((p) => ({ value: p, label: t(`enums.priority.${p}`) })),
          },
        ]}
        rowActions={[
          { label: t("actions.open"), run: open },
          {
            label: t("actions.accept"),
            visible: (row) => row.status === "submitted" && can("evidence.review_evidencerequest"),
            confirm: () => t("confirm.accept"),
            run: (row) =>
              post(`${BASE}requests/${display(row.id)}/review/`, { decision: "accept" }),
          },
          {
            label: t("actions.askCorrection"),
            visible: (row) => row.status === "submitted" && can("evidence.review_evidencerequest"),
            input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
            run: (row, notes) =>
              post(`${BASE}requests/${display(row.id)}/review/`, { decision: "correct", notes }),
          },
          {
            label: t("actions.reject"),
            danger: true,
            visible: (row) => row.status === "submitted" && can("evidence.review_evidencerequest"),
            input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
            run: (row, notes) =>
              post(`${BASE}requests/${display(row.id)}/review/`, { decision: "reject", notes }),
          },
          {
            label: t("actions.cancel"),
            danger: true,
            visible: (row) =>
              ["open", "correction_requested"].includes(display(row.status)) &&
              can("evidence.change_evidencerequest"),
            input: { label: t("fields.reason"), type: "textarea", required: true },
            run: (row, reason) => post(`${BASE}requests/${display(row.id)}/cancel/`, { reason }),
          },
        ]}
      />
      {selected !== null && <RequestDetail key={selected} id={selected} onChanged={bump} />}
    </>
  );
}
