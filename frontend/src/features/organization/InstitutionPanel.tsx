import { Button, TextInput } from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";
import { INSTITUTION_ENDPOINT, LOGO_ENDPOINT, getInstitution } from "@/shared/institution/api";
import type { InstitutionProfile } from "@/shared/institution/api";

const TEXT_FIELDS = [
  "name",
  "short_name",
  "legal_character",
  "snies_code",
  "tax_id",
  "city",
  "website",
] as const;
const COLOR_FIELDS = ["primary_color", "secondary_color"] as const;
const DEFAULT_COLORS: Record<(typeof COLOR_FIELDS)[number], string> = {
  primary_color: "#2563eb",
  secondary_color: "#64748b",
};

function formText(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

export function InstitutionProfileForm({ onChanged }: { onChanged?: () => void }) {
  const { t } = useTranslation("organization");
  const [profile, setProfile] = useState<InstitutionProfile | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [logoVersion, setLogoVersion] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getInstitution()
      .then((p) => {
        if (!cancelled) {
          setProfile(p);
          setState("ready");
        }
      })
      .catch(() => {
        if (!cancelled) setState("error");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body: Record<string, string> = {};
    for (const name of [...TEXT_FIELDS, ...COLOR_FIELDS]) body[name] = formText(form, name);
    setError(null);
    setMessage(null);
    try {
      setProfile(
        await apiRequest<InstitutionProfile>(INSTITUTION_ENDPOINT, { method: "PUT", body }),
      );
      setMessage(t("institution.saved"));
      onChanged?.();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("loadFailed"));
    }
  }

  async function uploadLogo(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    try {
      setProfile(
        await apiRequest<InstitutionProfile>(LOGO_ENDPOINT, {
          method: "PUT",
          body: new FormData(event.currentTarget),
        }),
      );
      setLogoVersion((v) => v + 1);
      setMessage(t("institution.logoSaved"));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("loadFailed"));
    }
  }

  if (state === "loading") return <p role="status">{t("common:status.loading")}</p>;
  if (state === "error") {
    return (
      <p className="cm-error" role="alert">
        {t("loadFailed")}
      </p>
    );
  }

  return (
    <section className="cm-section" aria-labelledby="institution-title">
      <h2 id="institution-title">{t("sections.institution")}</h2>
      {!profile && <p className="cm-muted">{t("institution.notConfigured")}</p>}
      <form className="cm-form" onSubmit={(event) => void save(event)}>
        {TEXT_FIELDS.map((name) => (
          <TextInput
            key={name}
            id={`inst-${name}`}
            labelText={t(`institution.fields.${name}`)}
            name={name}
            type="text"
            inputMode={name === "website" ? "url" : undefined}
            required={name === "name"}
            defaultValue={profile?.[name] ?? ""}
          />
        ))}
        {COLOR_FIELDS.map((name) => (
          <div className="cm-field" key={name}>
            <label className="cds--label" htmlFor={`inst-${name}`}>
              {t(`institution.fields.${name}`)}
            </label>
            <input
              id={`inst-${name}`}
              name={name}
              type="color"
              defaultValue={profile?.[name] ?? DEFAULT_COLORS[name]}
            />
          </div>
        ))}
        <div className="cm-actions">
          <Button type="submit">{t("institution.save")}</Button>
        </div>
      </form>
      {profile && (
        <form className="cm-form" onSubmit={(event) => void uploadLogo(event)}>
          {profile.has_logo && (
            <img
              className="cm-logo-preview"
              src={`${LOGO_ENDPOINT}?v=${String(logoVersion)}`}
              alt={t("institution.logoAlt")}
            />
          )}
          <TextInput
            id="inst-logo"
            labelText={t("institution.logo")}
            name="file"
            type="file"
            accept="image/png,image/jpeg"
            required
          />
          <div className="cm-actions">
            <Button type="submit">{t("institution.uploadLogo")}</Button>
          </div>
        </form>
      )}
      {message && <p role="status">{message}</p>}
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export function PeriodsPanel({ onChanged }: { onChanged?: () => void }) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const format = useFormatters();
  return (
    <ResourceList
      title={t("sections.periods")}
      endpoint="/api/v1/organization/periods/"
      onChanged={onChanged}
      createPermission="organization.add_academicperiod"
      columns={[
        { key: "code", label: t("columns.code") },
        { key: "name", label: t("columns.name") },
        {
          key: "start_date",
          label: t("columns.dates"),
          render: (row) =>
            `${format.day(display(row.start_date))} – ${format.day(display(row.end_date))}`,
        },
        {
          key: "is_current",
          label: t("columns.state"),
          render: (row) => (row.is_current ? t("state.current") : ""),
        },
      ]}
      fields={[
        { name: "code", label: t("columns.code"), type: "text", required: true },
        { name: "name", label: t("columns.name"), type: "text", required: true },
        { name: "kind", label: t("columns.kind"), type: "text" },
        { name: "start_date", label: t("columns.startDate"), type: "date", required: true },
        { name: "end_date", label: t("columns.endDate"), type: "date", required: true },
      ]}
      rowActions={
        can("organization.change_academicperiod")
          ? [
              {
                label: t("actions.makeCurrent"),
                visible: (row: Row) => row.is_current !== true,
                run: (row: Row) =>
                  apiRequest(`/api/v1/organization/periods/${display(row.id)}/make-current/`, {
                    method: "POST",
                  }),
              },
            ]
          : undefined
      }
    />
  );
}
