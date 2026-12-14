import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TextArea,
  TextInput,
} from "@carbon/react";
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
    <section className="cm-section">
      <div className="cm-section__header">
        <h2>
          {t("history.title", { code: observation.definition_code, period: observation.period })}
        </h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("actions.close")}
        </Button>
      </div>
      {revisions.length === 0 && !error && <p role="status">{t("history.empty")}</p>}
      {revisions.length > 0 && (
        <>
          <div className="cm-table-scroll">
            <Table size="sm">
              <TableHead>
                <TableRow>
                  <TableHeader scope="col">{t("history.revision")}</TableHeader>
                  <TableHeader scope="col">{t("history.value")}</TableHeader>
                  <TableHeader scope="col">{t("history.source")}</TableHeader>
                  <TableHeader scope="col">{t("history.author")}</TableHeader>
                  <TableHeader scope="col">{t("history.date")}</TableHeader>
                </TableRow>
              </TableHead>
              <TableBody>
                {revisions.map((revision) => (
                  <TableRow key={revision.id}>
                    <TableCell>{format.number(revision.revision)}</TableCell>
                    <TableCell>
                      {revision.value === null
                        ? revision.qualitative_value
                        : format.number(Number(revision.value))}
                    </TableCell>
                    <TableCell>{revision.source}</TableCell>
                    <TableCell>{revision.created_by_label}</TableCell>
                    <TableCell>{format.dateTime(revision.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <nav
            className="cm-actions"
            aria-label={t("history.title", {
              code: observation.definition_code,
              period: observation.period,
            })}
          >
            <span>{t("history.count", { count: revisionCount })}</span>
            <Button
              kind="tertiary"
              size="sm"
              type="button"
              disabled={revisionOffset === 0}
              onClick={() => setRevisionOffset(Math.max(0, revisionOffset - 10))}
            >
              {t("history.previous")}
            </Button>
            <Button
              kind="tertiary"
              size="sm"
              type="button"
              disabled={revisionOffset + 10 >= revisionCount}
              onClick={() => setRevisionOffset(revisionOffset + 10)}
            >
              {t("history.next")}
            </Button>
          </nav>
        </>
      )}
      {can("indicators.change_indicatorobservation") && (
        <form className="cm-form" onSubmit={(event) => void revise(event)}>
          <h3>{t("history.addRevision")}</h3>
          <TextInput
            id="revision-value"
            labelText={t("fields.value")}
            name="value"
            type="number"
            step="0.0001"
          />
          <TextInput
            id="revision-numerator"
            labelText={t("fields.numerator")}
            name="numerator"
            type="number"
            step="0.0001"
          />
          <TextInput
            id="revision-denominator"
            labelText={t("fields.denominator")}
            name="denominator"
            type="number"
            step="0.0001"
          />
          <TextArea
            id="revision-qualitative-value"
            labelText={t("fields.qualitativeValue")}
            name="qualitative_value"
          />
          <TextInput id="revision-source" labelText={t("fields.source")} name="source" required />
          <TextArea id="revision-notes" labelText={t("fields.notes")} name="notes" />
          {error && (
            <p className="cm-error" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy}>
            {t("actions.addRevision")}
          </Button>
        </form>
      )}
      {!can("indicators.change_indicatorobservation") && error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
