import {
  Button,
  Checkbox,
  CheckboxGroup,
  DatePicker,
  DatePickerInput,
  NumberInput,
  RadioButton,
  RadioButtonGroup,
  TextArea,
} from "@carbon/react";
import { useMemo, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router-dom";

import { LoadingState, Notice, PageHeader } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

type Survey = components["schemas"]["PublicSurvey"];
type Question = components["schemas"]["PublicQuestion"];
type Answer = string | string[];

function visible(q: Question, answers: Record<string, Answer>): boolean {
  if (!q.show_if_question) return true;
  const given = answers[q.show_if_question];
  const values = Array.isArray(given) ? given : given ? [given] : [];
  return values.some((v) => q.show_if_values.includes(v));
}

function Field({
  q,
  value,
  error,
  onChange,
}: {
  q: Question;
  value: Answer | undefined;
  error?: string;
  onChange: (value: Answer) => void;
}) {
  const { t } = useTranslation("surveys");
  const legend = `${q.text}${q.is_required ? " *" : ""}`;
  switch (q.kind) {
    case "single_choice":
    case "scale":
      return (
        <RadioButtonGroup
          legendText={legend}
          name={q.code}
          orientation={q.kind === "scale" ? "horizontal" : "vertical"}
          valueSelected={typeof value === "string" ? value : ""}
          onChange={(selected) => onChange(String(selected))}
          helperText={q.hint || undefined}
          invalid={Boolean(error)}
          invalidText={error}
        >
          {q.options.map((o) => (
            <RadioButton
              key={o.value}
              id={`${q.code}-${o.value}`}
              labelText={o.label}
              value={o.value}
            />
          ))}
        </RadioButtonGroup>
      );
    case "multiple_choice": {
      const current = Array.isArray(value) ? value : [];
      return (
        <CheckboxGroup
          legendText={legend}
          helperText={q.hint || undefined}
          invalid={Boolean(error)}
          invalidText={error}
        >
          {q.options.map((o) => (
            <Checkbox
              key={o.value}
              id={`${q.code}-${o.value}`}
              labelText={o.label}
              checked={current.includes(o.value)}
              onChange={(_event, { checked }) =>
                onChange(checked ? [...current, o.value] : current.filter((v) => v !== o.value))
              }
            />
          ))}
        </CheckboxGroup>
      );
    }
    case "number":
      return (
        <NumberInput
          id={q.code}
          label={legend}
          helperText={q.hint || undefined}
          min={q.min_value === null ? undefined : Number(q.min_value)}
          max={q.max_value === null ? undefined : Number(q.max_value)}
          allowEmpty
          value={typeof value === "string" && value !== "" ? Number(value) : ""}
          onChange={(_event, { value: next }) => onChange(String(next))}
          invalid={Boolean(error)}
          invalidText={error}
        />
      );
    case "date":
      return (
        <DatePicker
          datePickerType="single"
          dateFormat="Y-m-d"
          onChange={(dates) => {
            const first = dates[0];
            onChange(first ? first.toISOString().slice(0, 10) : "");
          }}
        >
          <DatePickerInput
            id={q.code}
            labelText={legend}
            placeholder={t("public.datePlaceholder")}
            helperText={q.hint || undefined}
            invalid={Boolean(error)}
            invalidText={error}
          />
        </DatePicker>
      );
    default:
      return (
        <TextArea
          id={q.code}
          labelText={legend}
          helperText={q.hint || undefined}
          maxCount={q.max_length ?? undefined}
          enableCounter={Boolean(q.max_length)}
          value={typeof value === "string" ? value : ""}
          onChange={(event) => onChange(event.target.value)}
          invalid={Boolean(error)}
          invalidText={error}
        />
      );
  }
}

/** Public, login-free answering page. The token in the link is the only credential. */
export default function PublicSurveyPage() {
  const { t } = useTranslation("surveys");
  const { token = "" } = useParams();
  const path = `/api/v1/surveys/respond/${encodeURIComponent(token)}/`;
  const { data, error, loading } = useApiData<Survey>(path, t("public.invalid"));
  const [answers, setAnswers] = useState<Record<string, Answer>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const shown = useMemo(
    () => (data ? data.questions.filter((q) => visible(q, answers)) : []),
    [data, answers],
  );

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const missing: Record<string, string> = {};
    for (const q of shown) {
      const v = answers[q.code];
      if (q.is_required && (v === undefined || v === "" || (Array.isArray(v) && v.length === 0))) {
        missing[q.code] = t("public.required");
      }
    }
    setErrors(missing);
    if (Object.keys(missing).length > 0) return;
    setBusy(true);
    setSubmitError(null);
    const body = Object.fromEntries(
      shown.filter((q) => answers[q.code] !== undefined).map((q) => [q.code, answers[q.code]]),
    );
    try {
      await apiRequest(path, { method: "POST", body: { answers: body } });
      setDone(true);
    } catch (caught) {
      if (caught instanceof ApiError) {
        setErrors(caught.fields);
        setSubmitError(caught.message);
      } else setSubmitError(t("public.failed"));
    } finally {
      setBusy(false);
    }
  }

  if (loading && !data) return <LoadingState />;
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return null;
  if (done)
    return (
      <>
        <PageHeader title={data.title} />
        <Notice kind="success">{t("public.thanks")}</Notice>
      </>
    );

  return (
    <>
      <PageHeader title={data.title} description={data.introduction || undefined} />
      <Notice kind="info" title={t("public.privacyTitle")}>
        <p className="cm-preformatted">{data.privacy_notice}</p>
        <p>{data.anonymous ? t("public.anonymous") : t("public.identified")}</p>
      </Notice>
      <form className="cm-survey-form" onSubmit={(event) => void submit(event)} noValidate>
        {shown.map((q, index) => {
          const previous = index > 0 ? shown[index - 1] : undefined;
          const heading = q.section && q.section !== previous?.section ? q.section : null;
          return (
            <div key={q.code} className="cm-survey-question">
              {heading && <h2>{heading}</h2>}
              <Field
                q={q}
                value={answers[q.code]}
                error={errors[q.code]}
                onChange={(value) => setAnswers({ ...answers, [q.code]: value })}
              />
            </div>
          );
        })}
        {submitError && <Notice kind="error">{submitError}</Notice>}
        <Button type="submit" disabled={busy}>
          {t("public.submit")}
        </Button>
      </form>
    </>
  );
}
