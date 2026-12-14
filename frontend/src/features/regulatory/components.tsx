import { Button, Select, SelectItem, Tag, TextArea } from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, apiRequest } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";

import SourceDocuments from "./SourceDocuments";
import { BASE, TARGET_PATHS, VERIFICATION_STATUSES } from "./api";
import type { Instrument, TreeNode, VerifyTarget } from "./api";
import { StatusTag } from "@/design-system";

export function VerificationBadge({ status }: { status: string }) {
  const { t } = useTranslation("regulatory");
  return <StatusTag status={status} label={t(`enums.verification.${status}`, status)} />;
}

function useLoad<T>(
  path: string,
  load: (path: string) => Promise<T>,
): { data: T | null; error: string | null } {
  const { t } = useTranslation();
  const [state, setState] = useState<{ path: string; data: T | null; error: string | null }>({
    path: "",
    data: null,
    error: null,
  });
  useEffect(() => {
    let cancelled = false;
    load(path)
      .then((data) => {
        if (!cancelled) setState({ path, data, error: null });
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          const message = error instanceof ApiError ? error.message : t("errors.generic");
          setState({ path, data: null, error: message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [path, load, t]);
  return state.path === path ? state : { data: null, error: null };
}

interface DecisionFormProps {
  title: string;
  /** Verification statuses the user may choose (official verification needs its own grant). */
  statuses?: readonly string[];
  /** Show the verification-status selector (validation); otherwise only notes are asked. */
  withStatus: boolean;
  submitLabel: string;
  onSubmit: (notes: string, status: string) => Promise<unknown>;
  onClose: () => void;
}

/** A justified decision (validation, return to draft): notes are always required. */
export function DecisionForm({
  title,
  statuses = VERIFICATION_STATUSES,
  withStatus,
  submitLabel,
  onSubmit,
  onClose,
}: DecisionFormProps) {
  const { t } = useTranslation("regulatory");
  const { t: tc } = useTranslation();
  const [error, setError] = useState<string | null>(null);

  async function handle(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const notes = form.get("notes");
    const status = form.get("to_status");
    setError(null);
    try {
      await onSubmit(
        typeof notes === "string" ? notes : "",
        typeof status === "string" ? status : "",
      );
      onClose();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : tc("errors.generic"));
    }
  }

  return (
    <section className="cm-section" aria-labelledby="decision-title">
      <h2 id="decision-title">{title}</h2>
      <form className="cm-form" onSubmit={(event) => void handle(event)}>
        {withStatus && (
          <Select
            id="decision-status"
            labelText={t("decision.status")}
            name="to_status"
            required
            defaultValue=""
          >
            <SelectItem value="" text="" />
            {statuses.map((status) => (
              <SelectItem key={status} value={status} text={t(`enums.verification.${status}`)} />
            ))}
          </Select>
        )}
        <TextArea id="decision-notes" labelText={t("decision.notes")} name="notes" required />
        {error && (
          <p className="cm-error" role="alert">
            {error}
          </p>
        )}
        <div className="cm-actions">
          <Button type="submit">{submitLabel}</Button>
          <Button kind="secondary" type="button" onClick={onClose}>
            {tc("table.cancel")}
          </Button>
        </div>
      </form>
    </section>
  );
}

const loadInstrument = (path: string) => apiRequest<Instrument>(path);
const loadTree = (path: string) => apiRequest<TreeNode[]>(path);

export function verify(target: VerifyTarget, id: number, status: string, notes: string) {
  return apiRequest(`${BASE}/${TARGET_PATHS[target]}/${String(id)}/verify/`, {
    method: "POST",
    body: { to_status: status, notes },
  });
}

/** Provenance of one instrument: official data, sources consulted and relations. */
export function InstrumentDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { t, i18n } = useTranslation("regulatory");
  const { t: tc } = useTranslation();
  const format = useFormatters();
  const { data, error } = useLoad(`${BASE}/instruments/${String(id)}/`, loadInstrument);
  const day = (value: string | null | undefined) => (value ? format.day(value) : t("detail.none"));

  return (
    <section className="cm-section" aria-labelledby="instrument-detail-title">
      <div className="cm-section__header">
        <h2 id="instrument-detail-title">{data?.citation ?? t("detail.title")}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("detail.close")}
        </Button>
      </div>
      {!data && !error && <p role="status">{tc("status.loading")}</p>}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {data && (
        <>
          <p lang="es">
            <strong>{data.official_name}</strong>
          </p>
          {i18n.language.startsWith("en") && data.official_name_en && (
            <p className="cm-muted">{t("detail.translation", { text: data.official_name_en })}</p>
          )}
          <dl className="cm-facts">
            <dt>{t("columns.authority")}</dt>
            <dd>{data.issuing_authority}</dd>
            <dt>{t("columns.sourceKind")}</dt>
            <dd>{t(`enums.sourceKind.${data.source_kind ?? "official_instrument"}`)}</dd>
            <dt>{t("columns.legalStatus")}</dt>
            <dd>{t(`enums.legalStatus.${data.legal_status ?? "unverified"}`)}</dd>
            <dt>{t("columns.verification")}</dt>
            <dd>
              <VerificationBadge status={data.verification_status} />
            </dd>
            <dt>{t("detail.issueDate")}</dt>
            <dd>{day(data.issue_date)}</dd>
            <dt>{t("detail.publicationDate")}</dt>
            <dd>{day(data.publication_date)}</dd>
            <dt>{t("detail.gazette")}</dt>
            <dd>{data.gazette_reference || t("detail.none")}</dd>
            <dt>{t("columns.effectiveFrom")}</dt>
            <dd>{day(data.effective_from)}</dd>
            <dt>{t("detail.officialSource")}</dt>
            <dd>
              {data.source_url ? (
                <a href={data.source_url} target="_blank" rel="noreferrer noopener">
                  {data.source_url}
                </a>
              ) : (
                t("detail.none")
              )}
            </dd>
          </dl>
          {data.summary && <p lang="es">{data.summary}</p>}
          {i18n.language.startsWith("en") && data.summary_en && (
            <p className="cm-muted">{t("detail.translation", { text: data.summary_en })}</p>
          )}
          {data.provenance_notes && (
            <>
              <h3>{t("detail.provenance")}</h3>
              <p lang="es">{data.provenance_notes}</p>
            </>
          )}
          <h3>{t("detail.sources")}</h3>
          <ul>
            {data.sources.map((source) => (
              <li key={source.id}>
                <a href={source.url} target="_blank" rel="noreferrer noopener">
                  {source.publisher || source.url}
                </a>{" "}
                <Tag size="sm" type="gray">
                  {t(`enums.accessKind.${source.access_kind}`)}
                </Tag>
                {source.accessed_on && (
                  <span className="cm-muted">
                    {" "}
                    {t("detail.accessedOn", { date: format.day(source.accessed_on) })}
                  </span>
                )}
                {source.notes && <span className="cm-muted"> {source.notes}</span>}
              </li>
            ))}
          </ul>
          <SourceDocuments instrumentId={data.id} documents={data.documents} />
          <h3>{t("detail.relations")}</h3>
          {data.outgoing_relations.length + data.incoming_relations.length === 0 ? (
            <p>{t("detail.none")}</p>
          ) : (
            <ul>
              {data.outgoing_relations.map((r) => (
                <li key={`o${String(r.id)}`}>
                  {t(`enums.relation.${r.relation_type}`)} {r.target_label}
                </li>
              ))}
              {data.incoming_relations.map((r) => (
                <li key={`i${String(r.id)}`}>
                  {t("detail.incoming", {
                    source: r.source_label,
                    relation: t(`enums.relation.${r.relation_type}`),
                  })}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

interface StructureProps {
  versionId: number;
  title: string;
  /** Nodes can only change (and be validated) while the version is a draft. */
  editable: boolean;
  refreshKey: number;
  onValidate: (node: TreeNode) => void;
  onClose: () => void;
}

export function VersionStructure({
  versionId,
  title,
  editable,
  refreshKey,
  onValidate,
  onClose,
}: StructureProps) {
  const { t } = useTranslation("regulatory");
  const { t: tc } = useTranslation();
  const { data, error } = useLoad(
    `${BASE}/versions/${String(versionId)}/tree/?r=${String(refreshKey)}`,
    loadTree,
  );
  return (
    <section className="cm-section" aria-labelledby="structure-title">
      <div className="cm-section__header">
        <h2 id="structure-title">{t("structure.title", { version: title })}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("detail.close")}
        </Button>
      </div>
      {!data && !error && <p role="status">{tc("status.loading")}</p>}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {data?.length === 0 && <p>{t("structure.empty")}</p>}
      {data && data.length > 0 && (
        <ul className="cm-tree">
          {data.map((node) => (
            <li key={node.id} style={{ marginInlineStart: `${String(node.depth * 1.5)}rem` }}>
              <strong>{node.code}</strong> <span lang="es">{node.name}</span>{" "}
              <span className="cm-muted">{node.source_reference}</span>{" "}
              <VerificationBadge status={node.verification_status} />{" "}
              {editable && (
                <Button kind="tertiary" size="sm" type="button" onClick={() => onValidate(node)}>
                  {t("actions.validate")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
