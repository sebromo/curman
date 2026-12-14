import { Button, Checkbox, Select, SelectItem, Tag, TextArea, TextInput } from "@carbon/react";
import { useCallback, useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";
import { StatusTag } from "@/design-system";

import {
  DECISION_OUTCOMES,
  FINDING_KINDS,
  PARTICIPANT_ROLES,
  QUALITY,
  REQUIREMENT_STATUSES,
  getFindings,
  getHistory,
  getPreviousProcesses,
  getProcess,
  getReadiness,
  processAction,
  updateProcess,
} from "./api";
import type {
  Finding,
  PaginatedQualityProcessList,
  QualityProcess,
  QualityProcessRelation,
  Readiness,
  StatusChange,
} from "./api";
import { useInstitutionRelations } from "@/shared/institution/relations";

function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

const BACKWARD_OR_CANCEL = new Set(["draft", "planning", "active", "evidence_collection"]);

function RequirementStatusSelect({ row, onDone }: { row: Row; onDone: () => void }) {
  const { t } = useTranslation("quality");
  const [error, setError] = useState<string | null>(null);
  const [askReason, setAskReason] = useState(false);

  async function save(body: Record<string, string>) {
    try {
      await apiRequest(`${QUALITY}/requirements/${display(row.id)}/`, { method: "PATCH", body });
      setError(null);
      setAskReason(false);
      onDone();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.failed"));
    }
  }

  return (
    <>
      <Select
        id={`requirement-status-${display(row.id)}`}
        labelText={t("requirements.statusFor", { code: display(row.code) })}
        hideLabel
        size="sm"
        value={askReason ? "not_applicable" : display(row.status)}
        onChange={(event) => {
          if (event.target.value === "not_applicable") setAskReason(true);
          else void save({ status: event.target.value });
        }}
      >
        {REQUIREMENT_STATUSES.map((s) => (
          <SelectItem key={s} value={s} text={t(`requirementStatus.${s}`)} />
        ))}
      </Select>
      {askReason && (
        <form
          className="cm-form cm-form--compact"
          onSubmit={(event) => {
            event.preventDefault();
            const reason = text(new FormData(event.currentTarget), "reason");
            void save({ status: "not_applicable", not_applicable_reason: reason });
          }}
        >
          <TextInput
            id={`requirement-na-reason-${display(row.id)}`}
            name="reason"
            required
            labelText={t("requirements.naReason")}
            hideLabel
            size="sm"
            placeholder={t("requirements.naReason")}
          />
          <Button type="submit">{t("actions.save")}</Button>
          <Button kind="secondary" type="button" onClick={() => setAskReason(false)}>
            {t("actions.cancel")}
          </Button>
        </form>
      )}
      {error && (
        <span className="cm-error" role="alert">
          {error}
        </span>
      )}
    </>
  );
}

export default function ProcessDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation("quality");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const format = useFormatters();
  const [process, setProcess] = useState<QualityProcess | null>(null);
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [history, setHistory] = useState<StatusChange[]>([]);
  const [previousProcesses, setPreviousProcesses] = useState<QualityProcessRelation[]>([]);
  const [previousCandidates, setPreviousCandidates] = useState<QualityProcess[]>([]);
  const [previousLoadError, setPreviousLoadError] = useState<string | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [selectedFindingIds, setSelectedFindingIds] = useState<number[]>([]);
  const [selectedPreviousIds, setSelectedPreviousIds] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const bump = useCallback(() => setRefresh((n) => n + 1), []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      getProcess(id),
      getReadiness(id),
      getHistory(id),
      getPreviousProcesses(id),
      getFindings(id),
    ])
      .then(([p, r, h, prior, findingPage]) => {
        if (cancelled) return;
        setProcess(p);
        setReadiness(r);
        setHistory(h);
        setPreviousProcesses(prior.results);
        setFindings(findingPage.results);
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [id, refresh]);

  useEffect(() => {
    if (!process) return;
    const subjectFilter =
      process.subject_kind === "program"
        ? process.program
          ? `program=${String(process.program)}`
          : null
        : process.responsible_unit
          ? `responsible_unit=${String(process.responsible_unit)}`
          : null;
    if (!subjectFilter) return;
    let cancelled = false;
    const statuses = ["closed", "archived"] as const;
    Promise.all(
      statuses.map((status) =>
        apiRequest<PaginatedQualityProcessList>(
          `${QUALITY}/processes/?${subjectFilter}&kind=${process.kind}&status=${status}&limit=200`,
        ),
      ),
    )
      .then((pages) => {
        if (!cancelled) {
          setPreviousLoadError(null);
          setSelectedPreviousIds([]);
          setPreviousCandidates(pages.flatMap((page) => page.results));
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setPreviousLoadError(caught instanceof ApiError ? caught.message : t("errors.failed"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [process, refresh, t]);

  async function run(action: string, body?: unknown): Promise<boolean> {
    setError(null);
    try {
      await processAction(id, action, body);
      bump();
      return true;
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.failed"));
      return false;
    }
  }

  async function saveTimeframe(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError(null);
    try {
      await updateProcess(id, {
        planned_start: text(form, "planned_start") || null,
        planned_end: text(form, "planned_end") || null,
        observation_start: text(form, "observation_start") || null,
        observation_end: text(form, "observation_end") || null,
      });
      bump();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.failed"));
    }
  }

  async function createImprovementPlan(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedFindingIds.length === 0) {
      setError(t("plan.selectFinding"));
      return;
    }
    const form = new FormData(event.currentTarget);
    const saved = await run("improvement-plan", {
      findings: selectedFindingIds,
      title: text(form, "title"),
      start_date: text(form, "start_date"),
      end_date: text(form, "end_date"),
    });
    if (saved) setSelectedFindingIds([]);
  }

  async function linkPreviousProcesses(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedPreviousIds.length === 0) return;
    const form = new FormData(event.currentTarget);
    const saved = await run("link-previous-processes", {
      previous_processes: selectedPreviousIds,
      previous_process_relation: text(form, "previous_process_relation"),
    });
    if (saved) setSelectedPreviousIds([]);
  }

  function onTransition(event: SubmitEvent<HTMLFormElement>, to: string) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run("transition", {
      to_status: to,
      notes: text(form, "notes"),
      submitted_on: text(form, "submitted_on") || null,
      external_reference: text(form, "external_reference"),
    });
  }

  if (loadError) {
    return (
      <p className="cm-error" role="alert">
        {t("errors.load")}
      </p>
    );
  }
  if (!process || !readiness) return <p role="status">{t("common:status.loading")}</p>;

  const canChange = can("quality_processes.change_qualityprocess");
  const pinEditable = process.status === "draft" || process.status === "planning";
  const locked = ["approved", "submitted", "closed", "archived", "cancelled"].includes(
    process.status,
  );
  const external = process.kind !== "self_evaluation";
  const availablePreviousProcesses = previousCandidates.filter(
    (candidate) =>
      candidate.id !== id &&
      !previousProcesses.some((relation) => relation.previous_process === candidate.id),
  );
  const planEligibleFindings = findings.filter(
    (finding) =>
      (finding.kind === "weakness" || finding.kind === "recommendation") &&
      finding.improvement_plan === null,
  );

  return (
    <section className="cm-section" aria-labelledby="process-title">
      <div className="cm-section__header">
        <h2 id="process-title">{process.name}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("actions.close")}
        </Button>
      </div>
      <dl className="cm-facts">
        <dt>{t("columns.kind")}</dt>
        <dd>{t(`kind.${process.kind}`)}</dd>
        <dt>{t("columns.subject")}</dt>
        <dd>{process.program_label ?? t("subject.institution")}</dd>
        <dt>{t("columns.unit")}</dt>
        <dd>{process.unit_label}</dd>
        <dt>{t("columns.status")}</dt>
        <dd>
          <Tag size="sm" type="gray">
            {t(`status.${process.status}`)}
          </Tag>
        </dd>
        <dt>{t("columns.referenceDate")}</dt>
        <dd>{process.reference_date ? format.day(process.reference_date) : "—"}</dd>
        {process.period_label && (
          <>
            <dt>{t("wizard.period")}</dt>
            <dd>{process.period_label}</dd>
          </>
        )}
        <dt>{t("wizard.plannedWindow")}</dt>
        <dd>
          {process.planned_start ? format.day(process.planned_start) : "—"} –{" "}
          {process.planned_end ? format.day(process.planned_end) : "—"}
        </dd>
        <dt>{t("wizard.observationWindow")}</dt>
        <dd>
          {process.observation_start ? format.day(process.observation_start) : "—"} –{" "}
          {process.observation_end ? format.day(process.observation_end) : "—"}
        </dd>
        <dt>{t("columns.version")}</dt>
        <dd>
          {process.framework_version_label ?? t("version.none")}
          {process.pin_provisional && (
            <span className="cm-warning"> {t("version.provisional")}</span>
          )}
          {process.pin_reason && <p className="cm-muted">{process.pin_reason}</p>}
        </dd>
        {process.evaluation_model_label && (
          <>
            <dt>{t("columns.evaluationModel")}</dt>
            <dd>{process.evaluation_model_label}</dd>
          </>
        )}
        {process.external_reference && (
          <>
            <dt>{t("columns.externalReference")}</dt>
            <dd>
              {process.external_reference}
              {process.submitted_on && ` (${format.day(process.submitted_on)})`}
            </dd>
          </>
        )}
        {process.status === "archived" && (
          <>
            <dt>{t("archive.archivedAt")}</dt>
            <dd>{process.archived_at ? format.day(process.archived_at) : "—"}</dd>
            <dt>{t("archive.retentionUntil")}</dt>
            <dd>
              {process.retention_until ? format.day(process.retention_until) : t("archive.noRule")}
              {process.retention_reached && (
                <>
                  {" "}
                  <StatusTag status="retention" tone="warning" label={t("archive.reached")} />
                </>
              )}
            </dd>
          </>
        )}
      </dl>
      {process.status === "archived" && (
        <div className="cm-actions">
          <Button
            kind="tertiary"
            size="sm"
            href={`${QUALITY}/processes/${String(process.id)}/archive-package/`}
          >
            {t("archive.download")}
          </Button>
          <p className="cm-help">{t("archive.help")}</p>
        </div>
      )}
      {canChange && !locked && (
        <form
          key={refresh}
          className="cm-form"
          aria-label={t("wizard.timeframe")}
          onSubmit={(event) => void saveTimeframe(event)}
        >
          <h3>{t("schedule.title")}</h3>
          <p className="cm-muted">{t("schedule.help")}</p>
          <TextInput
            id="edit-planned-start"
            labelText={t("wizard.plannedStart")}
            name="planned_start"
            type="date"
            defaultValue={process.planned_start ?? ""}
          />
          <TextInput
            id="edit-planned-end"
            labelText={t("wizard.plannedEnd")}
            name="planned_end"
            type="date"
            min={process.planned_start ?? undefined}
            defaultValue={process.planned_end ?? ""}
          />
          <TextInput
            id="edit-observation-start"
            labelText={t("wizard.observationStart")}
            name="observation_start"
            type="date"
            defaultValue={process.observation_start ?? ""}
          />
          <TextInput
            id="edit-observation-end"
            labelText={t("wizard.observationEnd")}
            name="observation_end"
            type="date"
            min={process.observation_start ?? undefined}
            defaultValue={process.observation_end ?? ""}
          />
          <div className="cm-actions">
            <Button type="submit">{t("actions.save")}</Button>
          </div>
        </form>
      )}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}

      {canChange && pinEditable && (
        <form
          className="cm-form"
          aria-label={t("version.title")}
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            const version = text(form, "version");
            void run("pin-version", {
              version: version ? Number(version) : null,
              reason: text(form, "reason"),
              include_unvalidated: form.get("include_unvalidated") !== null,
            });
          }}
        >
          <h3>{t("version.title")}</h3>
          <p className="cm-muted">{t("version.help")}</p>
          <TextInput
            id="pin-version"
            labelText={t("version.manual")}
            name="version"
            type="number"
            min={1}
          />
          <TextArea id="pin-reason" labelText={t("version.reason")} name="reason" />
          <Checkbox
            id="pin-unvalidated"
            labelText={t("version.includeUnvalidated")}
            name="include_unvalidated"
          />
          <div className="cm-actions">
            <Button type="submit">{t("version.pin")}</Button>
          </div>
        </form>
      )}

      <h3>{t("readiness.title")}</h3>
      <p>
        {t("readiness.summary", {
          total: readiness.requirement_count,
          percent: readiness.ready_percent === null ? "—" : format.number(readiness.ready_percent),
        })}
      </p>
      {readiness.without_evidence.length > 0 && (
        <p className="cm-warning">
          {t("readiness.withoutEvidence", { count: readiness.without_evidence.length })}
        </p>
      )}
      {readiness.with_unverified_evidence.length > 0 && (
        <p className="cm-warning">
          {t("readiness.unverifiedEvidence", {
            count: readiness.with_unverified_evidence.length,
          })}
        </p>
      )}

      {can("quality_processes.transition_qualityprocess") && (
        <div className="cm-actions">
          <h3>{t("transitions.title")}</h3>
          {readiness.transitions.map(({ to, blockers }) => (
            <form
              key={to}
              className="cm-form cm-form--compact"
              onSubmit={(event) => onTransition(event, to)}
            >
              {(to === "cancelled" ||
                (BACKWARD_OR_CANCEL.has(to) && to !== "evidence_collection") ||
                to === "consolidation") && (
                <TextInput
                  id={`transition-${to}-notes`}
                  name="notes"
                  labelText={t("transitions.notes")}
                  hideLabel
                  placeholder={t("transitions.notes")}
                />
              )}
              {to === "submitted" && (
                <>
                  <TextInput
                    id={`transition-${to}-submitted-on`}
                    name="submitted_on"
                    type="date"
                    required
                    labelText={t("transitions.submittedOn")}
                    hideLabel
                  />
                  <TextInput
                    id={`transition-${to}-external-reference`}
                    name="external_reference"
                    labelText={t("transitions.externalReference")}
                    hideLabel
                    placeholder={t("transitions.externalReference")}
                  />
                </>
              )}
              <Button type="submit" disabled={blockers.length > 0}>
                {t("transitions.to", { status: t(`status.${to}`) })}
              </Button>
              {blockers.length > 0 && (
                <ul className="cm-blockers">
                  {blockers.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              )}
            </form>
          ))}
          {external && <p className="cm-muted">{t("transitions.noExternalFiling")}</p>}
        </div>
      )}

      {canChange && process.framework_version && !locked && (
        <Button
          kind="tertiary"
          size="sm"
          type="button"
          onClick={() => void run("map-requirements")}
        >
          {t("requirements.map")}
        </Button>
      )}

      <ResourceList
        title={t("sections.requirements")}
        endpoint={`${QUALITY}/requirements/?process=${String(id)}`}
        refreshKey={refresh}
        pageSize={50}
        columns={[
          {
            key: "code",
            label: t("columns.code"),
            render: (row) => (
              <span style={{ paddingLeft: `${String(Number(row.depth) * 1.25)}rem` }}>
                {display(row.code)}
              </span>
            ),
          },
          { key: "name", label: t("columns.name") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) =>
              can("quality_processes.change_requirement") && !locked ? (
                <RequirementStatusSelect row={row} onDone={bump} />
              ) : (
                t(`requirementStatus.${display(row.status)}`)
              ),
          },
          { key: "evidence_count", label: t("columns.evidence") },
        ]}
      />

      <section aria-labelledby="previous-processes-title">
        <h3 id="previous-processes-title">{t("sections.previousProcesses")}</h3>
        {previousProcesses.length === 0 ? (
          <p>{t("history.noPreviousProcesses")}</p>
        ) : (
          <ul>
            {previousProcesses.map((relation) => (
              <li key={relation.id}>
                {relation.previous_process_name} —{" "}
                {t(`wizard.relation.${relation.previous_process_relation}`)} —{" "}
                {t(`status.${relation.previous_process_status}`)}
                {relation.previous_process_reference_date &&
                  ` (${format.day(relation.previous_process_reference_date)})`}
              </li>
            ))}
          </ul>
        )}
        {previousLoadError && (
          <p className="cm-error" role="alert">
            {previousLoadError}
          </p>
        )}
        {canChange && !locked && availablePreviousProcesses.length > 0 && (
          <form className="cm-form" onSubmit={(event) => void linkPreviousProcesses(event)}>
            <h4>{t("history.linkPreviousProcesses")}</h4>
            <Select
              id="detail-previous-relation"
              labelText={t("wizard.relationType")}
              name="previous_process_relation"
            >
              {(["continuity", "renewal", "reference"] as const).map((value) => (
                <SelectItem key={value} value={value} text={t(`wizard.relation.${value}`)} />
              ))}
            </Select>
            {availablePreviousProcesses.map((candidate) => (
              <Checkbox
                key={candidate.id}
                id={`link-previous-${candidate.id}`}
                labelText={
                  <>
                    {candidate.name} — {t(`status.${candidate.status}`)}
                  </>
                }
                checked={selectedPreviousIds.includes(candidate.id)}
                onChange={(event) => {
                  setSelectedPreviousIds((current) =>
                    event.target.checked
                      ? [...current, candidate.id]
                      : current.filter((value) => value !== candidate.id),
                  );
                }}
              />
            ))}
            <div className="cm-actions">
              <Button type="submit" disabled={selectedPreviousIds.length === 0}>
                {t("history.link")}
              </Button>
            </div>
          </form>
        )}
        {canChange &&
          !locked &&
          !previousLoadError &&
          availablePreviousProcesses.length === 0 &&
          previousProcesses.length === 0 && <p>{t("wizard.noPreviousProcesses")}</p>}
      </section>

      <ResourceList
        title={t("sections.participants")}
        endpoint={`${QUALITY}/participants/?process=${String(id)}`}
        refreshKey={refresh}
        createPermission={locked ? "__locked__" : "quality_processes.add_participant"}
        fixedValues={{ process: id }}
        columns={[
          { key: "person_label", label: t("columns.person") },
          {
            key: "role",
            label: t("columns.role"),
            render: (row) => t(`role.${display(row.role)}`),
          },
        ]}
        fields={[
          relations.person({ name: "person", label: t("columns.person"), required: true }),
          {
            name: "role",
            label: t("columns.role"),
            type: "select",
            required: true,
            options: PARTICIPANT_ROLES.map((r) => ({ value: r, label: t(`role.${r}`) })),
          },
          { name: "responsibilities", label: t("columns.responsibilities"), type: "textarea" },
        ]}
      />

      <ResourceList
        title={t("sections.findings")}
        endpoint={`${QUALITY}/findings/?process=${String(id)}`}
        refreshKey={refresh}
        createPermission={locked ? "__locked__" : "quality_processes.add_finding"}
        fixedValues={{ process: id }}
        onChanged={bump}
        columns={[
          {
            key: "kind",
            label: t("columns.kind"),
            render: (row) => t(`findingKind.${display(row.kind)}`),
          },
          { key: "requirement_code", label: t("columns.requirement") },
          { key: "description", label: t("columns.description") },
          {
            key: "improvement_plan",
            label: t("columns.plan"),
            render: (row) => (row.improvement_plan ? `#${display(row.improvement_plan)}` : ""),
          },
        ]}
        fields={[
          {
            name: "kind",
            label: t("columns.kind"),
            type: "select",
            required: true,
            options: FINDING_KINDS.map((k) => ({ value: k, label: t(`findingKind.${k}`) })),
          },
          {
            name: "requirement",
            label: t("columns.requirement"),
            type: "relation",
            endpoint: `${QUALITY}/requirements/?process=${String(id)}`,
            optionLabel: "code",
          },
          {
            name: "description",
            label: t("columns.description"),
            type: "textarea",
            required: true,
          },
        ]}
      />

      {canChange && planEligibleFindings.length === 0 && (
        <p className="cm-muted">{t("plan.noSelectableFindings")}</p>
      )}
      {canChange && planEligibleFindings.length > 0 && (
        <form
          className="cm-form"
          aria-label={t("plan.title")}
          onSubmit={(event) => void createImprovementPlan(event)}
        >
          <h3>{t("plan.title")}</h3>
          <p className="cm-muted">{t("plan.help")}</p>
          <fieldset>
            <legend>{t("plan.findings")}</legend>
            {planEligibleFindings.map((finding) => (
              <Checkbox
                key={finding.id}
                id={`plan-finding-${finding.id}`}
                labelText={
                  <>
                    {finding.requirement_code && `${finding.requirement_code} — `}
                    {finding.description}
                  </>
                }
                checked={selectedFindingIds.includes(finding.id)}
                onChange={(event) => {
                  setSelectedFindingIds((current) =>
                    event.target.checked
                      ? [...current, finding.id]
                      : current.filter((value) => value !== finding.id),
                  );
                }}
              />
            ))}
          </fieldset>
          <TextInput id="plan-title" labelText={t("plan.name")} name="title" required />
          <TextInput
            id="plan-start"
            labelText={t("plan.start")}
            name="start_date"
            type="date"
            required
          />
          <TextInput id="plan-end" labelText={t("plan.end")} name="end_date" type="date" required />
          <div className="cm-actions">
            <Button type="submit" disabled={selectedFindingIds.length === 0}>
              {t("plan.create")}
            </Button>
          </div>
        </form>
      )}

      {external &&
        process.status === "submitted" &&
        !process.decision &&
        can("quality_processes.add_externaldecision") && (
          <form
            className="cm-form"
            aria-label={t("decision.title")}
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void run("decision", {
                outcome: text(form, "outcome"),
                resolution_number: text(form, "resolution_number"),
                resolution_date: text(form, "resolution_date"),
                valid_years: text(form, "valid_years") ? Number(text(form, "valid_years")) : null,
                valid_until: text(form, "valid_until") || null,
                notes: text(form, "notes"),
                recommendations: text(form, "recommendations")
                  .split("\n")
                  .filter((line) => line.trim()),
              });
            }}
          >
            <h3>{t("decision.title")}</h3>
            <Select id="d-outcome" labelText={t("decision.outcome")} name="outcome" required>
              {DECISION_OUTCOMES.map((o) => (
                <SelectItem key={o} value={o} text={t(`outcome.${o}`)} />
              ))}
            </Select>
            <TextInput id="d-number" labelText={t("decision.number")} name="resolution_number" />
            <TextInput
              id="d-date"
              labelText={t("decision.date")}
              name="resolution_date"
              type="date"
              required
            />
            <TextInput
              id="d-years"
              labelText={t("decision.years")}
              name="valid_years"
              type="number"
              min={0}
              max={20}
            />
            <TextInput
              id="d-until"
              labelText={t("decision.until")}
              name="valid_until"
              type="date"
            />
            <TextArea
              id="d-recs"
              labelText={t("decision.recommendations")}
              name="recommendations"
            />
            <TextArea id="d-notes" labelText={t("decision.notes")} name="notes" />
            <div className="cm-actions">
              <Button type="submit">{t("decision.save")}</Button>
            </div>
          </form>
        )}
      {process.decision && (
        <p>
          {t("decision.recorded", {
            outcome: t(`outcome.${process.decision.outcome}`),
            number: process.decision.resolution_number,
            date: format.day(process.decision.resolution_date),
          })}
        </p>
      )}

      <h3>{t("sections.history")}</h3>
      {history.length === 0 ? (
        <p>{t("history.empty")}</p>
      ) : (
        <ol className="cm-history">
          {history.map((h) => (
            <li key={h.id}>
              {format.dateTime(h.occurred_at)} — {h.actor_username}: {t(`status.${h.from_status}`)}{" "}
              → {t(`status.${h.to_status}`)}
              {h.notes && <span className="cm-muted"> ({h.notes})</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
