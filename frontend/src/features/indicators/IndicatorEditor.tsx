import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, apiRequest } from "@/shared/api/client";

import { getDefinition, INDICATORS } from "./api";
import type { IndicatorDefinition } from "./api";

const MEASUREMENT_TYPES = ["count", "percentage", "rate", "average", "ratio", "currency"] as const;
const FREQUENCIES = ["monthly", "quarterly", "semester", "annual", "event_based", "other"] as const;

export default function IndicatorEditor({
  definitionId,
  onSaved,
  onCancel,
}: {
  definitionId: number;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation("indicators");
  const [definition, setDefinition] = useState<IndicatorDefinition | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getDefinition(definitionId)
      .then((value) => {
        if (!cancelled) setDefinition(value);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(caught instanceof ApiError ? caught.message : t("errors.load"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [definitionId, t]);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!definition) return;
    setBusy(true);
    setError(null);
    const form = new FormData(event.currentTarget);
    const fields = [
      "name",
      "definition",
      "dimension",
      "measurement_type",
      "unit",
      "frequency",
      "source",
      "population",
      "numerator_definition",
      "denominator_definition",
      "target",
      "effective_from",
      "effective_until",
    ] as const;
    const body: Record<string, string | number | null> = {};
    for (const field of fields) {
      const value = form.get(field);
      if (typeof value !== "string") continue;
      if (field === "target") body[field] = value === "" ? null : Number(value);
      else if (field === "effective_until") body[field] = value || null;
      else body[field] = value;
    }
    try {
      await apiRequest(`${INDICATORS}/definitions/${String(definition.id)}/`, {
        method: "PATCH",
        body,
      });
      onSaved();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.save"));
    } finally {
      setBusy(false);
    }
  }

  if (!definition) {
    return (
      <section className="card">
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : (
          <p role="status">{t("loading")}</p>
        )}
      </section>
    );
  }

  return (
    <section className="card">
      <h2>{t("editor.title", { code: definition.code, version: definition.version })}</h2>
      <form className="inline-form" onSubmit={(event) => void save(event)}>
        <label>
          {t("fields.name")}
          <input name="name" required defaultValue={definition.name} />
        </label>
        <label>
          {t("fields.definition")}
          <textarea name="definition" required defaultValue={definition.definition} />
        </label>
        <label>
          {t("fields.dimension")}
          <input name="dimension" required defaultValue={definition.dimension} />
        </label>
        <label>
          {t("fields.measurementType")}
          <select name="measurement_type" defaultValue={definition.measurement_type} required>
            {MEASUREMENT_TYPES.map((value) => (
              <option key={value} value={value}>
                {t(`measurement.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("fields.unit")}
          <input name="unit" required defaultValue={definition.unit} />
        </label>
        <label>
          {t("fields.frequency")}
          <select name="frequency" defaultValue={definition.frequency} required>
            {FREQUENCIES.map((value) => (
              <option key={value} value={value}>
                {t(`frequency.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("fields.source")}
          <textarea name="source" required defaultValue={definition.source} />
        </label>
        <label>
          {t("fields.population")}
          <textarea name="population" defaultValue={definition.population} />
        </label>
        <label>
          {t("fields.numerator")}
          <textarea name="numerator_definition" defaultValue={definition.numerator_definition} />
        </label>
        <label>
          {t("fields.denominator")}
          <textarea
            name="denominator_definition"
            defaultValue={definition.denominator_definition}
          />
        </label>
        <label>
          {t("fields.target")}
          <input name="target" type="number" step="0.0001" defaultValue={definition.target ?? ""} />
        </label>
        <label>
          {t("fields.effectiveFrom")}
          <input
            name="effective_from"
            type="date"
            required
            defaultValue={definition.effective_from.slice(0, 10)}
          />
        </label>
        <label>
          {t("fields.effectiveUntil")}
          <input
            name="effective_until"
            type="date"
            defaultValue={definition.effective_until?.slice(0, 10) ?? ""}
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="submit" disabled={busy}>
            {t("actions.save")}
          </button>
          <button type="button" onClick={onCancel} disabled={busy}>
            {t("actions.cancel")}
          </button>
        </div>
      </form>
    </section>
  );
}
