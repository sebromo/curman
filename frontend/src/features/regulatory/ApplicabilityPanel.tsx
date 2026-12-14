import { Button, Checkbox, Select, SelectItem, Tag, TextInput } from "@carbon/react";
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
      {notes && <p className="cm-muted">{notes}</p>}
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
    <section className="cm-section" aria-labelledby="resolve-title">
      <h2 id="resolve-title">{t("resolve.title")}</h2>
      <p className="cm-muted">{t("resolve.help")}</p>
      <form className="cm-form" onSubmit={(event) => void handle(event)}>
        <Select
          id="resolve-type"
          labelText={t("resolve.processType")}
          name="process_type"
          required
          defaultValue=""
        >
          <SelectItem value="" text="" />
          {types.map((type) => (
            <SelectItem key={type.code} value={type.code} text={typeName(type)} />
          ))}
        </Select>
        <TextInput
          id="resolve-date"
          labelText={t("resolve.referenceDate")}
          name="reference_date"
          type="date"
          required
        />
        <Select
          id="resolve-subject"
          labelText={t("resolve.subject")}
          name="subject_kind"
          defaultValue="program"
        >
          {SUBJECTS.map((subject) => (
            <SelectItem key={subject} value={subject} text={t(`enums.subject.${subject}`)} />
          ))}
        </Select>
        <Checkbox
          id="resolve-unvalidated"
          labelText={t("resolve.includeUnvalidated")}
          name="include_unvalidated"
        />
        <div className="cm-actions">
          <Button type="submit" disabled={busy}>
            {t("resolve.submit")}
          </Button>
        </div>
      </form>

      {busy && <p role="status">{tc("status.loading")}</p>}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {result && (
        <div aria-live="polite">
          <h3>{t(`enums.outcome.${result.outcome}`)}</h3>
          {result.provisional && (
            <p className="cm-warning" role="note">
              {t("resolve.provisional")}
            </p>
          )}
          {result.interpretive && (
            <p className="cm-warning" role="note">
              {t("resolve.interpretive")}
            </p>
          )}
          {result.warnings.map((warning) => (
            <p className="cm-warning" role="note" key={warning}>
              {t(`enums.warning.${warning}`, warning)}
            </p>
          ))}
          {result.version && (
            <p>
              {t("resolve.version", {
                framework: result.version.framework_name,
                label: result.version.label,
              })}{" "}
              {result.effect && (
                <Tag size="sm" type="gray">
                  {t(`enums.effect.${result.effect}`)}
                </Tag>
              )}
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
              <Button kind="tertiary" size="sm" type="button" onClick={() => void record()}>
                {t("resolve.record")}
              </Button>
            ))}
        </div>
      )}
    </section>
  );
}
