import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";

import { getObservationRevisions, INDICATORS } from "./api";
import type { IndicatorObservation, ObservationRevision } from "./api";

export default function ObservationHistory({
  observation,
  onClose,
  onRevised,
}: {
  observation: IndicatorObservation;
  onClose: () => void;
  onRevised: () => void;
}) {
  const { t } = useTranslation("indicators");
  const { can } = useAccess();
  const format = useFormatters();
  const [revisions, setRevisions] = useState<ObservationRevision[]>([]);
  const [revisionCount, setRevisionCount] = useState(0);
  const [revisionOffset, setRevisionOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getObservationRevisions(observation.id, revisionOffset)
      .then((page) => {
        if (!cancelled) {
          setRevisions(page.results);
          setRevisionCount(page.count);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(caught instanceof ApiError ? caught.message : t("errors.history"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [observation.id, revisionOffset, t]);

  async function revise(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    const body: Record<string, string> = {};
    for (const field of [
      "value",
      "numerator",
      "denominator",
      "qualitative_value",
      "source",
      "notes",
    ]) {
      const value = form.get(field);
      if (typeof value === "string" && value !== "") body[field] = value;
    }
    try {
      await apiRequest(`${INDICATORS}/observations/${String(observation.id)}/revise/`, {
        method: "POST",
        body,
      });
      onRevised();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.revise"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <h2>
          {t("history.title", { code: observation.definition_code, period: observation.period })}
        </h2>
        <button type="button" onClick={onClose}>
          {t("actions.close")}
        </button>
      </div>
      {revisions.length === 0 && !error && <p role="status">{t("history.empty")}</p>}
      {revisions.length > 0 && (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">{t("history.revision")}</th>
                  <th scope="col">{t("history.value")}</th>
                  <th scope="col">{t("history.source")}</th>
                  <th scope="col">{t("history.author")}</th>
                  <th scope="col">{t("history.date")}</th>
                </tr>
              </thead>
              <tbody>
                {revisions.map((revision) => (
                  <tr key={revision.id}>
                    <td>{format.number(revision.revision)}</td>
                    <td>
                      {revision.value === null
                        ? revision.qualitative_value
                        : format.number(Number(revision.value))}
                    </td>
                    <td>{revision.source}</td>
                    <td>{revision.created_by_label}</td>
                    <td>{format.dateTime(revision.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav
            className="pager"
            aria-label={t("history.title", {
              code: observation.definition_code,
              period: observation.period,
            })}
          >
            <span>{t("history.count", { count: revisionCount })}</span>
            <button
              type="button"
              disabled={revisionOffset === 0}
              onClick={() => setRevisionOffset(Math.max(0, revisionOffset - 10))}
            >
              {t("history.previous")}
            </button>
            <button
              type="button"
              disabled={revisionOffset + 10 >= revisionCount}
              onClick={() => setRevisionOffset(revisionOffset + 10)}
            >
              {t("history.next")}
            </button>
          </nav>
        </>
      )}
      {can("indicators.change_indicatorobservation") && (
        <form className="inline-form" onSubmit={(event) => void revise(event)}>
          <h3>{t("history.addRevision")}</h3>
          <label>
            {t("fields.value")}
            <input name="value" type="number" step="0.0001" />
          </label>
          <label>
            {t("fields.numerator")}
            <input name="numerator" type="number" step="0.0001" />
          </label>
          <label>
            {t("fields.denominator")}
            <input name="denominator" type="number" step="0.0001" />
          </label>
          <label>
            {t("fields.qualitativeValue")}
            <textarea name="qualitative_value" />
          </label>
          <label>
            {t("fields.source")}
            <input name="source" required />
          </label>
          <label>
            {t("fields.notes")}
            <textarea name="notes" />
          </label>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy}>
            {t("actions.addRevision")}
          </button>
        </form>
      )}
      {!can("indicators.change_indicatorobservation") && error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
