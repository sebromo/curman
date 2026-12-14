import { Button, Select, SelectItem, Tag, TextArea, TextInput } from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";

import {
  ACCESS_KINDS,
  ADD_DOCUMENT_PERMISSION,
  BASE,
  VALIDATE_PERMISSION,
  VIEW_DOCUMENT_PERMISSION,
} from "./api";
import type { InstrumentDocument } from "./api";

interface Props {
  instrumentId: number;
  documents: readonly InstrumentDocument[];
}

const field = (form: FormData, name: string) => {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
};

/** Stored copies of an instrument's text: checksum, provenance and who verified them. */
export default function SourceDocuments({ instrumentId, documents: initial }: Props) {
  const { t } = useTranslation("regulatory");
  const { t: tc } = useTranslation();
  const { can } = useAccess();
  const format = useFormatters();
  const [documents, setDocuments] = useState<InstrumentDocument[]>([...initial]);
  const [verifying, setVerifying] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = (failure: unknown) =>
    setError(failure instanceof ApiError ? failure.message : tc("errors.generic"));

  async function upload(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const body = new FormData(formElement);
    setError(null);
    setBusy(true);
    try {
      const created = await apiRequest<InstrumentDocument>(
        `${BASE}/instruments/${String(instrumentId)}/documents/`,
        { method: "POST", body },
      );
      setDocuments((current) => [created, ...current]);
      formElement.reset();
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  async function verify(event: SubmitEvent<HTMLFormElement>, id: number) {
    event.preventDefault();
    const notes = field(new FormData(event.currentTarget), "notes");
    setError(null);
    setBusy(true);
    try {
      const done = await apiRequest<InstrumentDocument>(`${BASE}/documents/${String(id)}/verify/`, {
        method: "POST",
        body: { notes },
      });
      setDocuments((current) => current.map((d) => (d.id === id ? done : d)));
      setVerifying(null);
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h3>{t("documents.title")}</h3>
      <p className="cm-muted">{t("documents.help")}</p>
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {documents.length === 0 ? (
        <p>{t("documents.empty")}</p>
      ) : (
        <ul>
          {documents.map((doc) => (
            <li key={doc.id}>
              {can(VIEW_DOCUMENT_PERMISSION) ? (
                <a href={`${BASE}/documents/${String(doc.id)}/download/`}>
                  {doc.original_filename}
                </a>
              ) : (
                doc.original_filename
              )}{" "}
              <Tag size="sm" type="gray">
                {t(`enums.accessKind.${doc.access_kind}`)}
              </Tag>{" "}
              <span className="cm-muted">
                {t("documents.provenance", {
                  publisher: doc.publisher,
                  date: format.day(doc.accessed_on),
                  user: doc.uploaded_by_name,
                })}
              </span>
              <br />
              <span className="cm-muted">{t("documents.checksum", { sha256: doc.sha256 })}</span>
              <br />
              {doc.verified_at ? (
                <span>
                  {t("documents.verified", {
                    user: doc.verified_by_name ?? "",
                    date: format.dateTime(doc.verified_at),
                  })}{" "}
                  <span className="cm-muted">{doc.verification_notes}</span>
                </span>
              ) : (
                <>
                  <span className="cm-warning">{t("documents.notVerified")}</span>{" "}
                  {can(VALIDATE_PERMISSION) && verifying !== doc.id && (
                    <Button
                      kind="tertiary"
                      size="sm"
                      type="button"
                      onClick={() => setVerifying(doc.id)}
                    >
                      {t("documents.verify")}
                    </Button>
                  )}
                </>
              )}
              {verifying === doc.id && (
                <form className="cm-form" onSubmit={(event) => void verify(event, doc.id)}>
                  <TextArea
                    id={`verify-notes-${String(doc.id)}`}
                    labelText={t("documents.verifyNotes")}
                    name="notes"
                    required
                  />
                  <div className="cm-actions">
                    <Button type="submit" disabled={busy}>
                      {t("documents.verify")}
                    </Button>
                    <Button
                      kind="tertiary"
                      size="sm"
                      type="button"
                      onClick={() => setVerifying(null)}
                    >
                      {tc("table.cancel")}
                    </Button>
                  </div>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
      {can(ADD_DOCUMENT_PERMISSION) && (
        <form className="cm-form" onSubmit={(event) => void upload(event)}>
          <TextInput
            id="document-file"
            labelText={t("documents.file")}
            name="file"
            type="file"
            accept=".pdf,.docx,.txt"
            required
          />
          <Select
            id="document-access-kind"
            labelText={t("documents.accessKind")}
            name="access_kind"
            required
            defaultValue=""
          >
            <SelectItem value="" text="" />
            {ACCESS_KINDS.map((kind) => (
              <SelectItem key={kind} value={kind} text={t(`enums.accessKind.${kind}`)} />
            ))}
          </Select>
          <TextInput
            id="document-publisher"
            labelText={t("documents.publisher")}
            name="publisher"
            required
            maxLength={200}
          />
          <TextInput
            id="document-url"
            labelText={t("documents.sourceUrl")}
            name="source_url"
            type="url"
            maxLength={500}
          />
          <TextInput
            id="document-accessed"
            labelText={t("documents.accessedOn")}
            name="accessed_on"
            type="date"
            required
          />
          <TextArea id="document-notes" labelText={t("documents.notes")} name="notes" />
          <div className="cm-actions">
            <Button type="submit" disabled={busy}>
              {t("documents.upload")}
            </Button>
          </div>
        </form>
      )}
    </>
  );
}
