import { Button, Select, SelectItem, TextArea, TextInput } from "@carbon/react";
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
      <section className="cm-section">
        {error ? (
          <p className="cm-error" role="alert">
            {error}
          </p>
        ) : (
          <p role="status">{t("loading")}</p>
        )}
      </section>
    );
  }

  return (
    <section className="cm-section">
      <h2>{t("editor.title", { code: definition.code, version: definition.version })}</h2>
      <form className="cm-form" onSubmit={(event) => void save(event)}>
        <TextInput
          id="indicator-name"
          labelText={t("fields.name")}
          name="name"
          required
          defaultValue={definition.name}
        />
        <TextArea
          id="indicator-definition"
          labelText={t("fields.definition")}
          name="definition"
          required
          defaultValue={definition.definition}
        />
        <TextInput
          id="indicator-dimension"
          labelText={t("fields.dimension")}
          name="dimension"
          required
          defaultValue={definition.dimension}
        />
        <Select
          id="indicator-measurement-type"
          labelText={t("fields.measurementType")}
          name="measurement_type"
          defaultValue={definition.measurement_type}
          required
        >
          {MEASUREMENT_TYPES.map((value) => (
            <SelectItem key={value} value={value} text={t(`measurement.${value}`)} />
          ))}
        </Select>
        <TextInput
          id="indicator-unit"
          labelText={t("fields.unit")}
          name="unit"
          required
          defaultValue={definition.unit}
        />
        <Select
          id="indicator-frequency"
          labelText={t("fields.frequency")}
          name="frequency"
          defaultValue={definition.frequency}
          required
        >
          {FREQUENCIES.map((value) => (
            <SelectItem key={value} value={value} text={t(`frequency.${value}`)} />
          ))}
        </Select>
        <TextArea
          id="indicator-source"
          labelText={t("fields.source")}
          name="source"
          required
          defaultValue={definition.source}
        />
        <TextArea
          id="indicator-population"
          labelText={t("fields.population")}
          name="population"
          defaultValue={definition.population}
        />
        <TextArea
          id="indicator-numerator-definition"
          labelText={t("fields.numerator")}
          name="numerator_definition"
          defaultValue={definition.numerator_definition}
        />
        <TextArea
          id="indicator-denominator-definition"
          labelText={t("fields.denominator")}
          name="denominator_definition"
          defaultValue={definition.denominator_definition}
        />
        <TextInput
          id="indicator-target"
          labelText={t("fields.target")}
          name="target"
          type="number"
          step="0.0001"
          defaultValue={definition.target ?? ""}
        />
        <TextInput
          id="indicator-effective-from"
          labelText={t("fields.effectiveFrom")}
          name="effective_from"
          type="date"
          required
          defaultValue={definition.effective_from.slice(0, 10)}
        />
        <TextInput
          id="indicator-effective-until"
          labelText={t("fields.effectiveUntil")}
          name="effective_until"
          type="date"
          defaultValue={definition.effective_until?.slice(0, 10) ?? ""}
        />
        {error && (
          <p className="cm-error" role="alert">
            {error}
          </p>
        )}
        <div className="cm-actions">
          <Button type="submit" disabled={busy}>
            {t("actions.save")}
          </Button>
          <Button kind="secondary" type="button" onClick={onCancel} disabled={busy}>
            {t("actions.cancel")}
          </Button>
        </div>
      </form>
    </section>
  );
}
