import { useCallback, useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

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
      <select
        aria-label={t("requirements.statusFor", { code: display(row.code) })}
        value={askReason ? "not_applicable" : display(row.status)}
        onChange={(event) => {
          if (event.target.value === "not_applicable") setAskReason(true);
          else void save({ status: event.target.value });
        }}
      >
        {REQUIREMENT_STATUSES.map((s) => (
          <option key={s} value={s}>
            {t(`requirementStatus.${s}`)}
          </option>
        ))}
      </select>
      {askReason && (
        <form
          className="inline-form compact"
          onSubmit={(event) => {
            event.preventDefault();
            const reason = text(new FormData(event.currentTarget), "reason");
            void save({ status: "not_applicable", not_applicable_reason: reason });
          }}
        >
          <input
            name="reason"
            required
            aria-label={t("requirements.naReason")}
            placeholder={t("requirements.naReason")}
          />
          <button type="submit">{t("actions.save")}</button>
          <button type="button" onClick={() => setAskReason(false)}>
            {t("actions.cancel")}
          </button>
        </form>
      )}
      {error && (
        <span className="error" role="alert">
          {error}
        </span>
      )}
    </>
  );
}

export default function ProcessDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation("quality");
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
      <p className="error" role="alert">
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
    <section className="card detail" aria-labelledby="process-title">
      <div className="card-header">
        <h2 id="process-title">{process.name}</h2>
        <button type="button" onClick={onClose}>
          {t("actions.close")}
        </button>
      </div>
      <dl className="facts">
        <dt>{t("columns.kind")}</dt>
        <dd>{t(`kind.${process.kind}`)}</dd>
        <dt>{t("columns.subject")}</dt>
        <dd>{process.program_label ?? t("subject.institution")}</dd>
        <dt>{t("columns.unit")}</dt>
        <dd>{process.unit_label}</dd>
        <dt>{t("columns.status")}</dt>
        <dd>
          <span className="badge">{t(`status.${process.status}`)}</span>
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
          {process.pin_provisional && <span className="warning"> {t("version.provisional")}</span>}
          {process.pin_reason && <p className="muted">{process.pin_reason}</p>}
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
      </dl>
      {canChange && !locked && (
        <form
          key={refresh}
          className="inline-form"
          aria-label={t("wizard.timeframe")}
          onSubmit={(event) => void saveTimeframe(event)}
        >
          <h3>{t("schedule.title")}</h3>
          <p className="muted">{t("schedule.help")}</p>
          <div className="field">
            <label htmlFor="edit-planned-start">{t("wizard.plannedStart")}</label>
            <input
              id="edit-planned-start"
              name="planned_start"
              type="date"
              defaultValue={process.planned_start ?? ""}
            />
          </div>
          <div className="field">
            <label htmlFor="edit-planned-end">{t("wizard.plannedEnd")}</label>
            <input
              id="edit-planned-end"
              name="planned_end"
              type="date"
              min={process.planned_start ?? undefined}
              defaultValue={process.planned_end ?? ""}
            />
          </div>
          <div className="field">
            <label htmlFor="edit-observation-start">{t("wizard.observationStart")}</label>
            <input
              id="edit-observation-start"
              name="observation_start"
              type="date"
              defaultValue={process.observation_start ?? ""}
            />
          </div>
          <div className="field">
            <label htmlFor="edit-observation-end">{t("wizard.observationEnd")}</label>
            <input
              id="edit-observation-end"
              name="observation_end"
              type="date"
              min={process.observation_start ?? undefined}
              defaultValue={process.observation_end ?? ""}
            />
          </div>
          <div className="form-actions">
            <button type="submit">{t("actions.save")}</button>
          </div>
        </form>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {canChange && pinEditable && (
        <form
          className="inline-form"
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
          <p className="muted">{t("version.help")}</p>
          <div className="field">
            <label htmlFor="pin-version">{t("version.manual")}</label>
            <input id="pin-version" name="version" type="number" min={1} />
          </div>
          <div className="field">
            <label htmlFor="pin-reason">{t("version.reason")}</label>
            <textarea id="pin-reason" name="reason" />
          </div>
          <div className="field">
            <label htmlFor="pin-unvalidated">{t("version.includeUnvalidated")}</label>
            <input id="pin-unvalidated" name="include_unvalidated" type="checkbox" />
          </div>
          <div className="form-actions">
            <button type="submit">{t("version.pin")}</button>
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
        <p className="warning">
          {t("readiness.withoutEvidence", { count: readiness.without_evidence.length })}
        </p>
      )}
      {readiness.with_unverified_evidence.length > 0 && (
        <p className="warning">
          {t("readiness.unverifiedEvidence", {
            count: readiness.with_unverified_evidence.length,
          })}
        </p>
      )}

      {can("quality_processes.transition_qualityprocess") && (
        <div className="transitions">
          <h3>{t("transitions.title")}</h3>
          {readiness.transitions.map(({ to, blockers }) => (
            <form
              key={to}
              className="inline-form compact"
              onSubmit={(event) => onTransition(event, to)}
            >
              {(to === "cancelled" ||
                (BACKWARD_OR_CANCEL.has(to) && to !== "evidence_collection") ||
                to === "consolidation") && (
                <input
                  name="notes"
                  aria-label={t("transitions.notes")}
                  placeholder={t("transitions.notes")}
                />
              )}
              {to === "submitted" && (
                <>
                  <input
                    name="submitted_on"
                    type="date"
                    required
                    aria-label={t("transitions.submittedOn")}
                  />
                  <input
                    name="external_reference"
                    aria-label={t("transitions.externalReference")}
                    placeholder={t("transitions.externalReference")}
                  />
                </>
              )}
              <button type="submit" disabled={blockers.length > 0}>
                {t("transitions.to", { status: t(`status.${to}`) })}
              </button>
              {blockers.length > 0 && (
                <ul className="blockers">
                  {blockers.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              )}
            </form>
          ))}
          {external && <p className="muted">{t("transitions.noExternalFiling")}</p>}
        </div>
      )}

      {canChange && process.framework_version && !locked && (
        <button type="button" onClick={() => void run("map-requirements")}>
          {t("requirements.map")}
        </button>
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
          <p className="error" role="alert">
            {previousLoadError}
          </p>
        )}
        {canChange && !locked && availablePreviousProcesses.length > 0 && (
          <form className="inline-form" onSubmit={(event) => void linkPreviousProcesses(event)}>
            <h4>{t("history.linkPreviousProcesses")}</h4>
            <div className="field">
              <label htmlFor="detail-previous-relation">{t("wizard.relationType")}</label>
              <select id="detail-previous-relation" name="previous_process_relation">
                {(["continuity", "renewal", "reference"] as const).map((value) => (
                  <option key={value} value={value}>
                    {t(`wizard.relation.${value}`)}
                  </option>
                ))}
              </select>
            </div>
            {availablePreviousProcesses.map((candidate) => (
              <label className="check-option" key={candidate.id}>
                <input
                  type="checkbox"
                  checked={selectedPreviousIds.includes(candidate.id)}
                  onChange={(event) => {
                    setSelectedPreviousIds((current) =>
                      event.target.checked
                        ? [...current, candidate.id]
                        : current.filter((value) => value !== candidate.id),
                    );
                  }}
                />
                {candidate.name} — {t(`status.${candidate.status}`)}
              </label>
            ))}
            <div className="form-actions">
              <button type="submit" disabled={selectedPreviousIds.length === 0}>
                {t("history.link")}
              </button>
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
          {
            name: "person",
            label: t("columns.person"),
            type: "relation",
            endpoint: "/api/v1/organization/people/",
            optionLabel: "full_name",
            required: true,
          },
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
        <p className="muted">{t("plan.noSelectableFindings")}</p>
      )}
      {canChange && planEligibleFindings.length > 0 && (
        <form
          className="inline-form"
          aria-label={t("plan.title")}
          onSubmit={(event) => void createImprovementPlan(event)}
        >
          <h3>{t("plan.title")}</h3>
          <p className="muted">{t("plan.help")}</p>
          <fieldset>
            <legend>{t("plan.findings")}</legend>
            {planEligibleFindings.map((finding) => (
              <label className="check-option" key={finding.id}>
                <input
                  type="checkbox"
                  checked={selectedFindingIds.includes(finding.id)}
                  onChange={(event) => {
                    setSelectedFindingIds((current) =>
                      event.target.checked
                        ? [...current, finding.id]
                        : current.filter((value) => value !== finding.id),
                    );
                  }}
                />
                {finding.requirement_code && `${finding.requirement_code} — `}
                {finding.description}
              </label>
            ))}
          </fieldset>
          <div className="field">
            <label htmlFor="plan-title">{t("plan.name")}</label>
            <input id="plan-title" name="title" required />
          </div>
          <div className="field">
            <label htmlFor="plan-start">{t("plan.start")}</label>
            <input id="plan-start" name="start_date" type="date" required />
          </div>
          <div className="field">
            <label htmlFor="plan-end">{t("plan.end")}</label>
            <input id="plan-end" name="end_date" type="date" required />
          </div>
          <div className="form-actions">
            <button type="submit" disabled={selectedFindingIds.length === 0}>
              {t("plan.create")}
            </button>
          </div>
        </form>
      )}

      {external &&
        process.status === "submitted" &&
        !process.decision &&
        can("quality_processes.add_externaldecision") && (
          <form
            className="inline-form"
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
            <div className="field">
              <label htmlFor="d-outcome">{t("decision.outcome")}</label>
              <select id="d-outcome" name="outcome" required>
                {DECISION_OUTCOMES.map((o) => (
                  <option key={o} value={o}>
                    {t(`outcome.${o}`)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="d-number">{t("decision.number")}</label>
              <input id="d-number" name="resolution_number" />
            </div>
            <div className="field">
              <label htmlFor="d-date">{t("decision.date")}</label>
              <input id="d-date" name="resolution_date" type="date" required />
            </div>
            <div className="field">
              <label htmlFor="d-years">{t("decision.years")}</label>
              <input id="d-years" name="valid_years" type="number" min={0} max={20} />
            </div>
            <div className="field">
              <label htmlFor="d-until">{t("decision.until")}</label>
              <input id="d-until" name="valid_until" type="date" />
            </div>
            <div className="field">
              <label htmlFor="d-recs">{t("decision.recommendations")}</label>
              <textarea id="d-recs" name="recommendations" />
            </div>
            <div className="field">
              <label htmlFor="d-notes">{t("decision.notes")}</label>
              <textarea id="d-notes" name="notes" />
            </div>
            <div className="form-actions">
              <button type="submit">{t("decision.save")}</button>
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
        <ol className="history">
          {history.map((h) => (
            <li key={h.id}>
              {format.dateTime(h.occurred_at)} — {h.actor_username}: {t(`status.${h.from_status}`)}{" "}
              → {t(`status.${h.to_status}`)}
              {h.notes && <span className="muted"> ({h.notes})</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
