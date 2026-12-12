import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";

import { BASE, RECORD_PERMISSION } from "./api";
import type { Page, ProcessType, Resolution, Rule } from "./api";

const SUBJECTS = ["program", "institution", "any"] as const;

function RuleLine({ rule }: { rule: Rule }) {
  const { t, i18n } = useTranslation("regulatory");
  const notes = i18n.language.startsWith("en") && rule.notes_en ? rule.notes_en : rule.notes;
  return (
    <li>
      <strong>{rule.code}</strong>{" "}
      {t("resolve.ruleSource", { source: rule.source_label, reference: rule.source_reference })}
      {notes && <p className="muted">{notes}</p>}
    </li>
  );
}

/** Asks the backend which framework version governs a process; it never guesses. */
export default function ApplicabilityPanel() {
  const { t, i18n } = useTranslation("regulatory");
  const { t: tc } = useTranslation();
  const [types, setTypes] = useState<ProcessType[]>([]);
  const [result, setResult] = useState<Resolution | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState<Record<string, string | boolean> | null>(null);
  const [recorded, setRecorded] = useState(false);
  const { can } = useAccess();

  useEffect(() => {
    let cancelled = false;
    apiRequest<Page<ProcessType>>(`${BASE}/process-types/?limit=200`)
      .then((page) => {
        if (!cancelled) setTypes(page.results);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  async function handle(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    for (const name of ["process_type", "reference_date", "subject_kind"]) {
      const value = form.get(name);
      if (typeof value === "string" && value) params.set(name, value);
    }
    params.set("include_unvalidated", form.get("include_unvalidated") !== null ? "true" : "false");
    setBusy(true);
    setError(null);
    setRecorded(false);
    try {
      setResult(await apiRequest<Resolution>(`${BASE}/rules/resolve/?${params.toString()}`));
      setQuestion({
        ...Object.fromEntries(params.entries()),
        include_unvalidated: params.get("include_unvalidated") === "true",
      });
    } catch (failure) {
      setResult(null);
      setError(failure instanceof ApiError ? failure.message : tc("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  async function record() {
    if (!question) return;
    setError(null);
    try {
      await apiRequest(`${BASE}/resolutions/record/`, {
        method: "POST",
        body: { ...question, as_of: result?.as_of },
      });
      setRecorded(true);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : tc("errors.generic"));
    }
  }

  const typeName = (type: ProcessType) =>
    i18n.language.startsWith("en") && type.name_en ? type.name_en : type.name;

  return (
    <section className="card" aria-labelledby="resolve-title">
      <h2 id="resolve-title">{t("resolve.title")}</h2>
      <p className="muted">{t("resolve.help")}</p>
      <form className="inline-form" onSubmit={(event) => void handle(event)}>
        <div className="field">
          <label htmlFor="resolve-type">{t("resolve.processType")}</label>
          <select id="resolve-type" name="process_type" required defaultValue="">
            <option value="" />
            {types.map((type) => (
              <option key={type.code} value={type.code}>
                {typeName(type)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="resolve-date">{t("resolve.referenceDate")}</label>
          <input id="resolve-date" name="reference_date" type="date" required />
        </div>
        <div className="field">
          <label htmlFor="resolve-subject">{t("resolve.subject")}</label>
          <select id="resolve-subject" name="subject_kind" defaultValue="program">
            {SUBJECTS.map((subject) => (
              <option key={subject} value={subject}>
                {t(`enums.subject.${subject}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="resolve-unvalidated">{t("resolve.includeUnvalidated")}</label>
          <input id="resolve-unvalidated" name="include_unvalidated" type="checkbox" />
        </div>
        <div className="form-actions">
          <button type="submit" disabled={busy}>
            {t("resolve.submit")}
          </button>
        </div>
      </form>

      {busy && <p role="status">{tc("status.loading")}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div aria-live="polite">
          <h3>{t(`enums.outcome.${result.outcome}`)}</h3>
          {result.provisional && (
            <p className="warning" role="note">
              {t("resolve.provisional")}
            </p>
          )}
          {result.interpretive && (
            <p className="warning" role="note">
              {t("resolve.interpretive")}
            </p>
          )}
          {result.warnings.map((warning) => (
            <p className="warning" role="note" key={warning}>
              {t(`enums.warning.${warning}`, warning)}
            </p>
          ))}
          {result.version && (
            <p>
              {t("resolve.version", {
                framework: result.version.framework_name,
                label: result.version.label,
              })}{" "}
              {result.effect && <span className="badge">{t(`enums.effect.${result.effect}`)}</span>}
            </p>
          )}
          {result.options.length > 0 && (
            <>
              <h4>{t("resolve.options")}</h4>
              <ul>
                {result.options.map((option) => (
                  <li key={option.id}>
                    {option.framework_name} {option.label}
                  </li>
                ))}
              </ul>
            </>
          )}
          {result.decisive_rules.length > 0 && (
            <>
              <h4>{t("resolve.decisive")}</h4>
              <ul>
                {result.decisive_rules.map((rule) => (
                  <RuleLine key={rule.id} rule={rule} />
                ))}
              </ul>
            </>
          )}
          {result.excluded.length > 0 && (
            <>
              <h4>{t("resolve.excluded")}</h4>
              <ul>
                {result.excluded.map((exclusion) => (
                  <li key={exclusion.rule.id}>
                    <strong>{exclusion.rule.code}</strong>{" "}
                    {t(`enums.exclusion.${exclusion.reason}`, exclusion.reason)}
                  </li>
                ))}
              </ul>
            </>
          )}
          {result.outcome === "no_rule" && <p>{t("resolve.noRuleHelp")}</p>}
          {can(RECORD_PERMISSION) &&
            (recorded ? (
              <p role="status">{t("resolve.recorded")}</p>
            ) : (
              <button type="button" onClick={() => void record()}>
                {t("resolve.record")}
              </button>
            ))}
        </div>
      )}
    </section>
  );
}
