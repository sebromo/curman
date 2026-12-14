import {
  Button,
  Select,
  SelectItem,
  Tab,
  TabList,
  TabPanel,
  TabPanels,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tabs,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { Notice, PageHeader, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

import DeliberationPanel from "./DeliberationPanel";
import { useInstitutionRelations } from "@/shared/institution/relations";

type Comparison = components["schemas"]["ProcessComparison"];

const Q = "/api/v1/quality/";
const TABS = ["assessments", "deliberations", "judgments", "activities", "reports"] as const;
type TabKey = (typeof TABS)[number];
const ACTIVITY_STATUSES = [
  "pending",
  "in_progress",
  "blocked",
  "awaiting_review",
  "done",
  "cancelled",
];

interface ProcessOption {
  id: number;
  name: string;
}

export default function QualityWorkPage() {
  const { t } = useTranslation("qualityWork");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [params, setParams] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const [compareWith, setCompareWith] = useState("");
  const processId = Number(params.get("process")) || null;
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as TabKey)
    : "assessments";
  const deliberationId = Number(params.get("deliberation")) || null;
  const processes = useApiData<{ results: ProcessOption[] }>(
    `${Q}processes/?limit=200`,
    t("errors.load"),
  );
  const bump = () => setRefresh((n) => n + 1);
  const post = (path: string, body: unknown = {}) =>
    apiRequest(path, { method: "POST", body }).finally(bump);
  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    setParams(next);
  };
  const byProcess = processId ? `?process=${String(processId)}` : "";
  const requirementField = {
    name: "requirement",
    label: t("fields.requirement"),
    type: "relation" as const,
    endpoint: `${Q}requirements/${byProcess}`,
    optionLabel: "name",
    required: true,
  };
  const status =
    (group: string, key = "status") =>
    (row: Row) => (
      <StatusTag status={display(row[key])} label={t(`enums.${group}.${display(row[key])}`)} />
    );

  return (
    <>
      <PageHeader title={t("title")} description={t("description")} />
      <Select
        id="work-process"
        labelText={t("fields.process")}
        value={processId ? String(processId) : ""}
        onChange={(event) => setParam("process", event.target.value || null)}
      >
        <SelectItem value="" text={t("allProcesses")} />
        {processes.data?.results.map((p) => (
          <SelectItem key={p.id} value={String(p.id)} text={p.name} />
        ))}
      </Select>
      <Tabs
        selectedIndex={TABS.indexOf(tab)}
        onChange={({ selectedIndex }) => setParam("tab", TABS[selectedIndex] ?? "assessments")}
      >
        <TabList aria-label={t("tabs.label")}>
          {TABS.map((key) => (
            <Tab key={key}>{t(`tabs.${key}`)}</Tab>
          ))}
        </TabList>
        <TabPanels>
          <TabPanel>
            <Notice kind="info">{t("help.assessments")}</Notice>
            <ResourceList
              title={t("sections.assignments")}
              endpoint={`${Q}assessment-assignments/${byProcess}`}
              createPermission="quality_processes.add_assessmentassignment"
              refreshKey={refresh}
              columns={[
                { key: "requirement_code", label: t("fields.requirement") },
                { key: "assessor_label", label: t("fields.assessor") },
                { key: "due_date", label: t("fields.dueDate") },
                { key: "is_active", label: t("fields.active") },
              ]}
              fields={
                processId
                  ? [
                      { ...requirementField, required: false, helperText: t("help.wholeProcess") },
                      relations.person({
                        name: "assessor",
                        label: t("fields.assessor"),
                        required: true,
                      }),
                      { name: "due_date", label: t("fields.dueDate"), type: "date" },
                      { name: "instructions", label: t("fields.instructions"), type: "textarea" },
                    ]
                  : undefined
              }
              fixedValues={processId ? { process: processId } : undefined}
              rowActions={[
                {
                  label: t("actions.end"),
                  visible: (row) =>
                    row.is_active === true && can("quality_processes.add_assessmentassignment"),
                  confirm: () => t("confirm.end"),
                  run: (row) => post(`${Q}assessment-assignments/${display(row.id)}/end/`),
                },
              ]}
            />
            <ResourceList
              title={t("sections.assessments")}
              description={t("help.assessmentPrivacy")}
              endpoint={`${Q}assessments/${byProcess}`}
              createPermission="quality_processes.add_individualassessment"
              refreshKey={refresh}
              columns={[
                { key: "requirement_code", label: t("fields.requirement") },
                { key: "assessor_label", label: t("fields.assessor") },
                { key: "value", label: t("fields.value") },
                { key: "level_label", label: t("fields.level") },
                { key: "status", label: t("fields.status"), render: status("assessment") },
                { key: "revision", label: t("fields.revision") },
              ]}
              fields={
                processId
                  ? [
                      requirementField,
                      { name: "value", label: t("fields.value"), type: "number" },
                      { name: "level_label", label: t("fields.level"), type: "text" },
                      {
                        name: "argument",
                        label: t("fields.argument"),
                        type: "textarea",
                        required: true,
                      },
                      { name: "strengths", label: t("fields.strengths"), type: "textarea" },
                      { name: "weaknesses", label: t("fields.weaknesses"), type: "textarea" },
                      { name: "evidence_gaps", label: t("fields.evidenceGaps"), type: "textarea" },
                      {
                        name: "improvement_proposals",
                        label: t("fields.proposals"),
                        type: "textarea",
                      },
                    ]
                  : undefined
              }
              rowActions={[
                {
                  label: t("actions.submit"),
                  visible: (row) => row.status === "draft" || row.status === "revision_requested",
                  confirm: () => t("confirm.submitAssessment"),
                  run: (row) => post(`${Q}assessments/${display(row.id)}/submit/`),
                },
                {
                  label: t("actions.requestRevision"),
                  visible: (row) =>
                    row.status === "submitted" &&
                    can("quality_processes.review_individualassessment"),
                  input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
                  run: (row, notes) =>
                    post(`${Q}assessments/${display(row.id)}/request-revision/`, { notes }),
                },
                {
                  label: t("actions.withdraw"),
                  danger: true,
                  visible: (row) => row.status !== "withdrawn",
                  input: { label: t("fields.reason"), type: "textarea", required: true },
                  run: (row, reason) =>
                    post(`${Q}assessments/${display(row.id)}/withdraw/`, { reason }),
                },
              ]}
            />
          </TabPanel>
          <TabPanel>
            <ResourceList
              title={t("sections.deliberations")}
              endpoint={`${Q}deliberations/${byProcess}`}
              createPermission="quality_processes.add_deliberation"
              refreshKey={refresh}
              columns={[
                { key: "requirement_code", label: t("fields.requirement") },
                { key: "committee_label", label: t("fields.committee") },
                { key: "status", label: t("fields.status"), render: status("deliberation") },
                {
                  key: "consensus",
                  label: t("fields.consensus"),
                  render: (row) =>
                    row.consensus ? t(`enums.consensus.${display(row.consensus)}`) : "",
                },
              ]}
              fields={
                processId
                  ? [
                      requirementField,
                      relations.committee({
                        name: "committee",
                        label: t("fields.committee"),
                        required: false,
                      }),
                    ]
                  : undefined
              }
              rowActions={[
                {
                  label: t("actions.open"),
                  run: (row) => {
                    setParam("deliberation", display(row.id));
                    return Promise.resolve();
                  },
                },
              ]}
            />
            {deliberationId !== null && (
              <DeliberationPanel key={deliberationId} id={deliberationId} onChanged={bump} />
            )}
          </TabPanel>
          <TabPanel>
            <Notice kind="info">{t("help.judgments")}</Notice>
            <ResourceList
              title={t("sections.judgments")}
              endpoint={`${Q}judgments/${byProcess}`}
              createPermission="quality_processes.add_academicjudgment"
              refreshKey={refresh}
              columns={[
                { key: "requirement_code", label: t("fields.requirement") },
                { key: "version", label: t("fields.version") },
                { key: "value", label: t("fields.value") },
                { key: "level_label", label: t("fields.level") },
                { key: "status", label: t("fields.status"), render: status("judgment") },
                { key: "decided_on", label: t("fields.decidedOn") },
              ]}
              fields={
                processId
                  ? [
                      requirementField,
                      {
                        name: "deliberation",
                        label: t("fields.deliberation"),
                        type: "relation",
                        endpoint: `${Q}deliberations/${byProcess}&status=closed`,
                        optionLabel: "requirement_code",
                      },
                      { name: "value", label: t("fields.value"), type: "number" },
                      { name: "level_label", label: t("fields.level"), type: "text" },
                      {
                        name: "justification",
                        label: t("fields.justification"),
                        type: "textarea",
                        required: true,
                      },
                      { name: "strengths", label: t("fields.strengths"), type: "textarea" },
                      { name: "findings", label: t("fields.findings"), type: "textarea" },
                      { name: "opportunities", label: t("fields.opportunities"), type: "textarea" },
                    ]
                  : undefined
              }
              rowActions={[
                {
                  label: t("actions.sendToReview"),
                  visible: (row) => row.status === "draft",
                  confirm: () => t("confirm.sendToReview"),
                  run: (row) => post(`${Q}judgments/${display(row.id)}/submit/`),
                },
                {
                  label: t("actions.approve"),
                  visible: (row) =>
                    row.status === "in_review" && can("quality_processes.approve_academicjudgment"),
                  confirm: () => t("confirm.approve"),
                  run: (row) => post(`${Q}judgments/${display(row.id)}/approve/`),
                },
                {
                  label: t("actions.return"),
                  visible: (row) =>
                    row.status === "in_review" && can("quality_processes.approve_academicjudgment"),
                  input: { label: t("fields.reviewNotes"), type: "textarea", required: true },
                  run: (row, notes) => post(`${Q}judgments/${display(row.id)}/return/`, { notes }),
                },
                {
                  label: t("actions.correct"),
                  visible: (row) =>
                    row.status === "approved" && can("quality_processes.add_academicjudgment"),
                  input: { label: t("fields.correctionReason"), type: "textarea", required: true },
                  run: (row, reason) =>
                    post(`${Q}judgments/${display(row.id)}/correct/`, { reason }),
                },
              ]}
            />
          </TabPanel>
          <TabPanel>
            <ResourceList
              title={t("sections.activities")}
              endpoint={`${Q}activities/${byProcess}`}
              createPermission="quality_processes.add_processactivity"
              refreshKey={refresh}
              searchable
              columns={[
                { key: "title", label: t("fields.title") },
                {
                  key: "kind",
                  label: t("fields.kind"),
                  render: (row) => t(`enums.activityKind.${display(row.kind)}`),
                },
                { key: "responsible_label", label: t("fields.responsible") },
                { key: "due_date", label: t("fields.dueDate") },
                { key: "progress", label: t("fields.progress") },
                { key: "status", label: t("fields.status"), render: status("activity") },
              ]}
              fields={
                processId
                  ? [
                      { name: "title", label: t("fields.title"), type: "text", required: true },
                      {
                        name: "kind",
                        label: t("fields.kind"),
                        type: "select",
                        options: ["task", "milestone", "deliverable"].map((k) => ({
                          value: k,
                          label: t(`enums.activityKind.${k}`),
                        })),
                      },
                      { name: "description", label: t("fields.description"), type: "textarea" },
                      { ...requirementField, required: false },
                      relations.person({
                        name: "responsible",
                        label: t("fields.responsible"),
                        required: false,
                      }),
                      { name: "start_date", label: t("fields.startDate"), type: "date" },
                      { name: "due_date", label: t("fields.dueDate"), type: "date" },
                      {
                        name: "requires_deliverable",
                        label: t("fields.requiresDeliverable"),
                        type: "checkbox",
                      },
                    ]
                  : undefined
              }
              fixedValues={processId ? { process: processId } : undefined}
              rowActions={[
                {
                  label: t("actions.changeStatus"),
                  visible: (row) => row.status !== "done" && row.status !== "cancelled",
                  input: {
                    label: t("fields.newStatus"),
                    type: "select",
                    required: true,
                    options: ACTIVITY_STATUSES.map((s) => ({
                      value: s,
                      label: t(`enums.activity.${s}`),
                    })),
                    helperText: t("help.activityStatus"),
                  },
                  run: (row, to_status) =>
                    post(`${Q}activities/${display(row.id)}/status/`, { to_status }),
                },
                {
                  label: t("actions.block"),
                  visible: (row) => row.status === "pending" || row.status === "in_progress",
                  input: { label: t("fields.blockedReason"), type: "textarea", required: true },
                  run: (row, notes) =>
                    post(`${Q}activities/${display(row.id)}/status/`, {
                      to_status: "blocked",
                      notes,
                    }),
                },
              ]}
            />
          </TabPanel>
          <TabPanel>
            {processId === null ? (
              <Notice kind="info">{t("reports.chooseProcess")}</Notice>
            ) : (
              <section className="cm-section">
                <h2>{t("reports.title")}</h2>
                <p className="cm-help">{t("reports.help")}</p>
                <div className="cm-row-actions">
                  <Button
                    kind="tertiary"
                    size="md"
                    href={`${Q}processes/${String(processId)}/report/?as=pdf`}
                  >
                    {t("reports.pdf")}
                  </Button>
                  <Button
                    kind="tertiary"
                    size="md"
                    href={`${Q}processes/${String(processId)}/report/?as=xlsx`}
                  >
                    {t("reports.xlsx")}
                  </Button>
                  <Button
                    kind="tertiary"
                    size="md"
                    href={`${Q}processes/${String(processId)}/report/?as=csv`}
                  >
                    {t("reports.csv")}
                  </Button>
                </div>
                <h3>{t("reports.compareTitle")}</h3>
                <Select
                  id="compare-with"
                  labelText={t("reports.compareWith")}
                  value={compareWith}
                  onChange={(event) => setCompareWith(event.target.value)}
                >
                  <SelectItem value="" text="" />
                  {processes.data?.results
                    .filter((p) => p.id !== processId)
                    .map((p) => (
                      <SelectItem key={p.id} value={String(p.id)} text={p.name} />
                    ))}
                </Select>
                {compareWith && <ComparisonView current={processId} other={Number(compareWith)} />}
              </section>
            )}
          </TabPanel>
        </TabPanels>
      </Tabs>
    </>
  );
}

function ComparisonView({ current, other }: { current: number; other: number }) {
  const { t } = useTranslation("qualityWork");
  const { data, error } = useApiData<Comparison>(
    `${Q}processes/${String(current)}/compare/?other=${String(other)}`,
    t("errors.load"),
  );
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return null;
  return (
    <>
      {data.warnings.map((w) => (
        <Notice key={w} kind="warning">
          {t(`reports.warnings.${w}`)}
        </Notice>
      ))}
      <div className="cm-table-scroll">
        <Table size="sm">
          <caption>
            {t("reports.compareCaption", { a: data.current.name, b: data.previous.name })}
          </caption>
          <TableHead>
            <TableRow>
              <TableHeader scope="col">{t("fields.requirement")}</TableHeader>
              <TableHeader scope="col">{t("reports.previous")}</TableHeader>
              <TableHeader scope="col">{t("reports.current")}</TableHeader>
              <TableHeader scope="col">{t("reports.delta")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {data.requirements.map((r) => (
              <TableRow key={r.code}>
                <TableHeader scope="row">
                  {r.code} {r.name}
                  {!r.in_previous && ` (${t("reports.new")})`}
                  {r.name_changed && ` (${t("reports.renamed")})`}
                </TableHeader>
                <TableCell>{r.previous_value ?? (r.previous_level || "—")}</TableCell>
                <TableCell>{r.current_value ?? (r.current_level || "—")}</TableCell>
                <TableCell>{r.delta ?? "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {data.only_in_previous.length > 0 && (
        <p className="cm-help">
          {t("reports.removed", { codes: data.only_in_previous.join(", ") })}
        </p>
      )}
    </>
  );
}
