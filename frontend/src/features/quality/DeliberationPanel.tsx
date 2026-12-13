import { Button, NumberInput, Select, SelectItem, TextArea } from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, Section, StatusTag } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Deliberation = components["schemas"]["Deliberation"];

const BASE = "/api/v1/quality/deliberations/";
const ENTRY_KINDS = [
  "observation",
  "objection",
  "evidence_request",
  "proposal",
  "dissent",
] as const;
const CONSENSUS = ["unanimous", "consensus", "majority", "no_agreement"] as const;

function field(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

/** The deliberation record: contributions are append-only; closing records the agreement. */
export default function DeliberationPanel({
  id,
  onChanged,
}: {
  id: number;
  onChanged: () => void;
}) {
  const { t } = useTranslation("qualityWork");
  const { can } = useAccess();
  const format = useFormatters();
  const { data, error, reload } = useApiData<Deliberation>(
    `${BASE}${String(id)}/`,
    t("errors.load"),
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [kind, setKind] = useState<string>("observation");

  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <LoadingState />;
  const deliberation = data;
  const open = deliberation.status === "open";

  async function send(
    event: SubmitEvent<HTMLFormElement>,
    path: string,
    build: (f: FormData) => unknown,
  ) {
    event.preventDefault();
    const formElement = event.currentTarget;
    setActionError(null);
    try {
      await apiRequest(`${BASE}${String(deliberation.id)}/${path}/`, {
        method: "POST",
        body: build(new FormData(formElement)),
      });
      formElement.reset();
      reload();
      onChanged();
    } catch (caught) {
      setActionError(caught instanceof ApiError ? caught.message : t("errors.action"));
    }
  }

  return (
    <Section
      title={t("deliberation.title", {
        code: deliberation.requirement_code,
        name: deliberation.requirement_name,
      })}
      level={2}
    >
      <p>
        <StatusTag
          status={deliberation.status}
          label={t(`enums.deliberation.${deliberation.status}`)}
        />
        {deliberation.committee_label && ` · ${deliberation.committee_label}`}
      </p>
      {!open && (
        <Notice kind="info" title={t(`enums.consensus.${deliberation.consensus}`)}>
          <p>{deliberation.conclusion}</p>
          {deliberation.dissent_summary && (
            <p>
              <strong>{t("deliberation.dissent")}:</strong> {deliberation.dissent_summary}
            </p>
          )}
        </Notice>
      )}
      <h3>{t("deliberation.entries")}</h3>
      {deliberation.entries.length === 0 ? (
        <p className="cm-help">{t("deliberation.noEntries")}</p>
      ) : (
        <ol className="cm-timeline">
          {deliberation.entries.map((e) => (
            <li key={e.id}>
              <strong>{t(`enums.entry.${e.kind}`)}</strong> · {e.author_username} ·{" "}
              {format.dateTime(e.created_at)}
              {e.proposed_value && ` · ${t("deliberation.proposed", { value: e.proposed_value })}`}
              <p className="cm-preformatted">{e.text}</p>
            </li>
          ))}
        </ol>
      )}
      {actionError && <Notice kind="error">{actionError}</Notice>}
      {open && (
        <form
          className="cm-inline-form"
          onSubmit={(event) =>
            void send(event, "contribute", (f) => ({
              kind: field(f, "kind"),
              text: field(f, "text"),
              proposed_value:
                kind === "proposal" && field(f, "proposed_value") !== ""
                  ? field(f, "proposed_value")
                  : null,
            }))
          }
        >
          <Select
            id="entry-kind"
            name="kind"
            labelText={t("fields.entryKind")}
            value={kind}
            onChange={(e) => setKind(e.target.value)}
          >
            {ENTRY_KINDS.map((k) => (
              <SelectItem key={k} value={k} text={t(`enums.entry.${k}`)} />
            ))}
          </Select>
          <TextArea
            id="entry-text"
            name="text"
            labelText={t("fields.contribution")}
            rows={3}
            required
          />
          {kind === "proposal" && (
            <NumberInput
              id="entry-value"
              name="proposed_value"
              label={t("fields.proposedValue")}
              allowEmpty
              step={0.01}
            />
          )}
          <Button type="submit" size="md" kind="tertiary">
            {t("actions.contribute")}
          </Button>
        </form>
      )}
      {open && can("quality_processes.close_deliberation") && (
        <form
          className="cm-inline-form"
          onSubmit={(event) =>
            void send(event, "close", (f) => ({
              consensus: field(f, "consensus"),
              conclusion: field(f, "conclusion"),
              dissent_summary: field(f, "dissent_summary"),
            }))
          }
        >
          <h3>{t("deliberation.close")}</h3>
          <Select
            id="consensus"
            name="consensus"
            labelText={t("fields.consensus")}
            required
            defaultValue=""
          >
            <SelectItem value="" text="" />
            {CONSENSUS.map((k) => (
              <SelectItem key={k} value={k} text={t(`enums.consensus.${k}`)} />
            ))}
          </Select>
          <TextArea
            id="conclusion"
            name="conclusion"
            labelText={t("fields.conclusion")}
            rows={3}
            required
          />
          <TextArea
            id="dissent"
            name="dissent_summary"
            labelText={t("fields.dissent")}
            helperText={t("help.dissent")}
            rows={2}
          />
          <Button type="submit" size="md">
            {t("actions.closeDeliberation")}
          </Button>
        </form>
      )}
    </Section>
  );
}
