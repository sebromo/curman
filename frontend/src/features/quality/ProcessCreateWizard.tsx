import { useEffect, useMemo, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import Prerequisites from "@/shared/components/Prerequisites";
import type { Prerequisite, PrerequisiteStatus } from "@/shared/components/Prerequisites";
import { useFormatters } from "@/shared/i18n/format";
import { sectionPath } from "@/shared/institution/setup";

import { QUALITY } from "./api";
import type { QualityProcess, QualityProcessRequest } from "./api";

type Kind = QualityProcess["kind"];
type Subject = "program" | "institution";
type Program = components["schemas"]["Program"];
type Unit = components["schemas"]["OrganizationalUnit"];
type Period = components["schemas"]["AcademicPeriod"];
type ProcessType = components["schemas"]["ProcessType"];
type ExistingProcess = components["schemas"]["QualityProcess"];

interface Page<T> {
  count: number;
  results: T[];
}

interface Options {
  programs: Program[];
  units: Unit[];
  periods: Period[];
  processTypes: ProcessType[];
  previousProcesses: ExistingProcess[];
  /** Why each required source offers nothing ("complete" when it has usable records). */
  status: {
    programs: PrerequisiteStatus;
    units: PrerequisiteStatus;
    processTypes: PrerequisiteStatus;
  };
}

function list<T>(endpoint: string): Promise<Page<T>> {
  const query = endpoint.includes("?") ? "&" : "?";
  return apiRequest<Page<T>>(`${endpoint}${query}limit=200`);
}

/** Each source loads on its own: one the user may not read does not break the others. */
type Loaded<T> = { ok: true; rows: T[] } | { ok: false; forbidden: boolean; message: string };

async function load<T>(endpoint: string): Promise<Loaded<T>> {
  try {
    return { ok: true, rows: (await list<T>(endpoint)).results };
  } catch (caught) {
    return {
      ok: false,
      forbidden: caught instanceof ApiError && caught.status === 403,
      message: caught instanceof ApiError ? caught.message : "",
    };
  }
}

function sourceStatus<T>(
  source: Loaded<T>,
  usable: T[],
  moduleEnabled: boolean,
): PrerequisiteStatus {
  if (!source.ok) return moduleEnabled ? "no_permission" : "unavailable";
  if (usable.length > 0) return "complete";
  return source.rows.length > 0 ? "inactive_only" : "missing";
}

export default function ProcessCreateWizard({
  kind,
  onCancel,
  onCreated,
}: {
  kind: Kind;
  onCancel: () => void;
  onCreated: (id: number) => void;
}) {
  const { t } = useTranslation("quality");
  const { can, isModuleEnabled } = useAccess();
  const format = useFormatters();
  const [subject, setSubject] = useState<Subject>("program");
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [programId, setProgramId] = useState("");
  const [unitId, setUnitId] = useState("");
  const [periodId, setPeriodId] = useState("");
  const [processTypeId, setProcessTypeId] = useState("");
  const [description, setDescription] = useState("");
  const [referenceDate, setReferenceDate] = useState("");
  const [plannedStart, setPlannedStart] = useState("");
  const [plannedEnd, setPlannedEnd] = useState("");
  const [observationStart, setObservationStart] = useState("");
  const [observationEnd, setObservationEnd] = useState("");
  const [previousProcessIds, setPreviousProcessIds] = useState<number[]>([]);
  const [previousProcessRelation, setPreviousProcessRelation] =
    useState<QualityProcessRequest["previous_process_relation"]>("continuity");
  const [options, setOptions] = useState<Options | null>(null);
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);

  const domain = kind === "accreditation" ? "cna" : "men";

  useEffect(() => {
    let cancelled = false;
    const optional = <T,>(source: Loaded<T>): T[] => (source.ok ? source.rows : []);
    Promise.all([
      load<Program>("/api/v1/curriculum/programs/"),
      load<Unit>("/api/v1/organization/units/"),
      load<Period>("/api/v1/organization/periods/"),
      kind === "self_evaluation"
        ? Promise.resolve<Loaded<ProcessType>>({ ok: true, rows: [] })
        : load<ProcessType>(`/api/v1/regulatory/process-types/?domain=${domain}&is_active=true`),
      load<ExistingProcess>(`${QUALITY}/processes/?kind=${kind}&status=closed`),
      load<ExistingProcess>(`${QUALITY}/processes/?kind=${kind}&status=archived`),
    ])
      .then(([programs, units, periods, processTypes, closed, archived]) => {
        if (cancelled) return;
        // Every source failing for another reason than permissions is a real loading error.
        const failure = [programs, units, processTypes].find((r) => !r.ok && !r.forbidden);
        if (failure && !failure.ok) {
          setLoadingError(failure.message || t("errors.failed"));
          return;
        }
        setLoadingError(null);
        const usablePrograms = optional(programs).filter((item) => item.is_active !== false);
        const usableUnits = optional(units).filter((item) => item.is_active);
        const usableTypes = optional(processTypes).filter((item) => item.is_active !== false);
        const next: Options = {
          programs: usablePrograms,
          units: usableUnits,
          periods: optional(periods).filter((item) => item.is_active !== false),
          processTypes: usableTypes,
          previousProcesses: [...optional(closed), ...optional(archived)],
          status: {
            programs: sourceStatus(programs, usablePrograms, isModuleEnabled("curriculum")),
            units: sourceStatus(units, usableUnits, true),
            processTypes:
              kind === "self_evaluation"
                ? "complete"
                : sourceStatus(processTypes, usableTypes, true),
          },
        };
        setOptions(next);
        // Start with a subject that can actually be chosen.
        if (next.status.programs !== "complete" && next.status.units === "complete") {
          setSubject("institution");
        }
      })
      .catch(() => {
        if (!cancelled) setLoadingError(t("errors.failed"));
      });
    return () => {
      cancelled = true;
    };
  }, [domain, kind, retry, t, isModuleEnabled]);

  const previousOptions = useMemo(() => {
    if (!options) return [];
    return options.previousProcesses.filter((process) => {
      if (process.subject_kind !== subject) return false;
      return subject === "program"
        ? String(process.program) === programId
        : String(process.responsible_unit) === unitId;
    });
  }, [options, programId, subject, unitId]);

  function move(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (step < 2) setStep((current) => current + 1);
    else void submit();
  }

  async function submit() {
    setBusy(true);
    setError(null);
    const payload: QualityProcessRequest = {
      kind,
      subject_kind: subject,
      name: name.trim(),
      ...(subject === "program" && programId ? { program: Number(programId) } : {}),
      ...(subject === "institution" && unitId ? { responsible_unit: Number(unitId) } : {}),
      ...(periodId ? { period: Number(periodId) } : {}),
      ...(kind !== "self_evaluation" && processTypeId
        ? { process_type: Number(processTypeId) }
        : {}),
      ...(description.trim() ? { description: description.trim() } : {}),
      ...(referenceDate ? { reference_date: referenceDate } : {}),
      ...(plannedStart ? { planned_start: plannedStart } : {}),
      ...(plannedEnd ? { planned_end: plannedEnd } : {}),
      ...(observationStart ? { observation_start: observationStart } : {}),
      ...(observationEnd ? { observation_end: observationEnd } : {}),
      ...(previousProcessIds.length > 0
        ? {
            previous_processes: previousProcessIds,
            previous_process_relation: previousProcessRelation,
          }
        : {}),
    };
    try {
      const created = await apiRequest<QualityProcess>(`${QUALITY}/processes/`, {
        method: "POST",
        body: payload,
      });
      onCreated(created.id);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.failed"));
      setBusy(false);
    }
  }

  if (loadingError) {
    return (
      <section className="card" aria-labelledby="process-create-title">
        <h2 id="process-create-title">{t("wizard.title")}</h2>
        <p className="error" role="alert">
          {loadingError}
        </p>
        <div className="form-actions">
          <button type="button" onClick={() => setRetry((current) => current + 1)}>
            {t("actions.retry")}
          </button>
          <button type="button" onClick={onCancel}>
            {t("actions.cancel")}
          </button>
        </div>
      </section>
    );
  }

  if (!options) return <p role="status">{t("common:status.loading")}</p>;

  // The process needs a subject (a program or an institutional unit) and, for accreditation and
  // qualified registration, a procedure from the regulatory framework. If any of that is missing
  // the user sees what to configure before typing anything.
  const { status } = options;
  const noSubject = status.programs !== "complete" && status.units !== "complete";
  if (noSubject || status.processTypes !== "complete") {
    const items: Prerequisite[] = [
      {
        key: "programs",
        label: t("prerequisites.programs"),
        status: status.programs,
        to:
          isModuleEnabled("curriculum") && can("curriculum.view_academicprogram")
            ? "/curriculum"
            : undefined,
      },
      {
        key: "units",
        label: t("prerequisites.units"),
        status: status.units,
        to: can("organization.view_organizationalunit") ? sectionPath("units") : undefined,
      },
    ];
    const blocking = noSubject ? items : [];
    if (kind !== "self_evaluation" && status.processTypes !== "complete") {
      blocking.push({
        key: "processTypes",
        label: t("prerequisites.processTypes"),
        status: status.processTypes,
        to: can("regulatory_framework.view_frameworkversion") ? "/regulatory" : undefined,
      });
    }
    return (
      <section className="card" aria-labelledby="process-create-title">
        <div className="card-header">
          <h2 id="process-create-title">{t("wizard.title")}</h2>
          <button type="button" onClick={onCancel}>
            {t("actions.cancel")}
          </button>
        </div>
        <Prerequisites
          action={t(`kind.${kind}`)}
          items={blocking}
          onDone={{
            label: t("prerequisites.checkAgain"),
            run: () => {
              setOptions(null);
              setRetry((current) => current + 1);
            },
          }}
        />
      </section>
    );
  }

  return (
    <section className="card" aria-labelledby="process-create-title">
      <div className="card-header">
        <h2 id="process-create-title">{t("wizard.title")}</h2>
        <button type="button" onClick={onCancel}>
          {t("actions.cancel")}
        </button>
      </div>
      <ol className="wizard-steps" aria-label={t("wizard.steps")}>
        {(["scope", "timeframe", "history"] as const).map((key, index) => (
          <li key={key} aria-current={step === index ? "step" : undefined}>
            {t(`wizard.${key}`)}
          </li>
        ))}
      </ol>
      <form className="inline-form" onSubmit={move}>
        {step === 0 && (
          <fieldset>
            <legend>{t("wizard.scope")}</legend>
            <div className="field">
              <label htmlFor="process-name">{t("columns.name")}</label>
              <input
                id="process-name"
                required
                maxLength={300}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-subject">{t("columns.subject")}</label>
              <select
                id="process-subject"
                value={subject}
                onChange={(event) => {
                  const value = event.target.value;
                  if (value === "program" || value === "institution") {
                    setSubject(value);
                    setProgramId("");
                    setUnitId("");
                    setPreviousProcessIds([]);
                  }
                }}
              >
                {(["program", "institution"] as const).map((value) => (
                  <option
                    key={value}
                    value={value}
                    disabled={(value === "program" ? status.programs : status.units) !== "complete"}
                  >
                    {t(`subject.${value}`)}
                  </option>
                ))}
              </select>
            </div>
            {subject === "program" ? (
              <div className="field">
                <label htmlFor="process-program">{t("columns.program")}</label>
                <select
                  id="process-program"
                  required
                  value={programId}
                  onChange={(event) => {
                    setProgramId(event.target.value);
                    setPreviousProcessIds([]);
                  }}
                >
                  <option value="" />
                  {options.programs.map((program) => (
                    <option key={program.id} value={program.id}>
                      {program.code} — {program.name}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <div className="field">
                <label htmlFor="process-unit">{t("columns.unit")}</label>
                <select
                  id="process-unit"
                  required
                  value={unitId}
                  onChange={(event) => {
                    setUnitId(event.target.value);
                    setPreviousProcessIds([]);
                  }}
                >
                  <option value="" />
                  {options.units.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.code} — {unit.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {kind !== "self_evaluation" && (
              <div className="field">
                <label htmlFor="process-type">{t("columns.procedure")}</label>
                <select
                  id="process-type"
                  required
                  value={processTypeId}
                  onChange={(event) => setProcessTypeId(event.target.value)}
                >
                  <option value="" />
                  {options.processTypes.map((processType) => (
                    <option key={processType.id} value={processType.id}>
                      {processType.code} — {processType.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div className="field">
              <label htmlFor="process-period">{t("wizard.period")}</label>
              <select
                id="process-period"
                value={periodId}
                onChange={(event) => setPeriodId(event.target.value)}
              >
                <option value="" />
                {options.periods.map((period) => (
                  <option key={period.id} value={period.id}>
                    {period.name} ({format.day(period.start_date)} – {format.day(period.end_date)})
                  </option>
                ))}
              </select>
            </div>
          </fieldset>
        )}
        {step === 1 && (
          <fieldset>
            <legend>{t("wizard.timeframe")}</legend>
            <div className="field">
              <label htmlFor="process-description">{t("columns.description")}</label>
              <textarea
                id="process-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-reference">{t("columns.referenceDate")}</label>
              <input
                id="process-reference"
                type="date"
                value={referenceDate}
                onChange={(event) => setReferenceDate(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-planned-start">{t("wizard.plannedStart")}</label>
              <input
                id="process-planned-start"
                type="date"
                value={plannedStart}
                onChange={(event) => setPlannedStart(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-planned-end">{t("wizard.plannedEnd")}</label>
              <input
                id="process-planned-end"
                type="date"
                min={plannedStart || undefined}
                value={plannedEnd}
                onChange={(event) => setPlannedEnd(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-observation-start">{t("wizard.observationStart")}</label>
              <input
                id="process-observation-start"
                type="date"
                value={observationStart}
                onChange={(event) => setObservationStart(event.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="process-observation-end">{t("wizard.observationEnd")}</label>
              <input
                id="process-observation-end"
                type="date"
                min={observationStart || undefined}
                value={observationEnd}
                onChange={(event) => setObservationEnd(event.target.value)}
              />
            </div>
          </fieldset>
        )}
        {step === 2 && (
          <fieldset>
            <legend>{t("wizard.history")}</legend>
            <p className="muted">{t("wizard.historyHelp")}</p>
            {previousOptions.length === 0 ? (
              <p>{t("wizard.noPreviousProcesses")}</p>
            ) : (
              <>
                <div className="field">
                  <label htmlFor="previous-relation">{t("wizard.relationType")}</label>
                  <select
                    id="previous-relation"
                    value={previousProcessRelation}
                    onChange={(event) => {
                      const value = event.target.value;
                      if (value === "continuity" || value === "renewal" || value === "reference") {
                        setPreviousProcessRelation(value);
                      }
                    }}
                  >
                    {(["continuity", "renewal", "reference"] as const).map((value) => (
                      <option key={value} value={value}>
                        {t(`wizard.relation.${value}`)}
                      </option>
                    ))}
                  </select>
                </div>
                {previousOptions.map((previous) => (
                  <label className="check-option" key={previous.id}>
                    <input
                      type="checkbox"
                      checked={previousProcessIds.includes(previous.id)}
                      onChange={(event) => {
                        setPreviousProcessIds((current) =>
                          event.target.checked
                            ? [...current, previous.id]
                            : current.filter((id) => id !== previous.id),
                        );
                      }}
                    />
                    {previous.name} — {t(`status.${previous.status}`)}
                  </label>
                ))}
              </>
            )}
          </fieldset>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          {step > 0 && (
            <button type="button" onClick={() => setStep((current) => current - 1)} disabled={busy}>
              {t("wizard.back")}
            </button>
          )}
          <button type="submit" disabled={busy}>
            {busy ? t("common:status.loading") : step === 2 ? t("wizard.create") : t("wizard.next")}
          </button>
        </div>
      </form>
    </section>
  );
}
