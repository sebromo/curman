import { Button, TextInput } from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldDef, FieldOption } from "@/shared/components/ResourceList";
import { PageHeader, StatusTag } from "@/design-system";
import { useInstitutionRelations } from "@/shared/institution/relations";

const LEVELS = [
  "technical",
  "technological",
  "undergraduate",
  "specialization",
  "masters",
  "doctorate",
];
const MODALITIES = ["on_site", "virtual", "blended", "distance"];

interface Comparison {
  added: string[];
  removed: string[];
  changed: unknown[];
  credits: number[];
  label: string;
}

export default function CurriculumPage() {
  const { t } = useTranslation("curriculum");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const [refresh, setRefresh] = useState(0);
  const [draftOf, setDraftOf] = useState<{ id: string; label: string } | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const options = (group: string, values: string[]): FieldOption[] =>
    values.map((value) => ({ value, label: t(`enums.${group}.${value}`) }));
  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : t("errors.generic"));
  const programFields: FieldDef[] = [
    { name: "code", label: t("columns.code"), type: "text", required: true },
    { name: "name", label: t("columns.name"), type: "text", required: true },
    {
      name: "level",
      label: t("columns.level"),
      type: "select",
      required: true,
      options: options("level", LEVELS),
    },
    {
      name: "modality",
      label: t("columns.modality"),
      type: "select",
      required: true,
      options: options("modality", MODALITIES),
    },
    relations.unit({ name: "unit", label: t("fields.unit"), required: true }),
  ];
  // A version or review can register its program on the spot, with the same fields and API.
  const programRelation: FieldDef = {
    name: "program",
    label: t("columns.program"),
    type: "relation",
    endpoint: "/api/v1/curriculum/programs/",
    required: true,
    create: {
      title: t("entities.program"),
      endpoint: "/api/v1/curriculum/programs/",
      permission: "curriculum.add_academicprogram",
      fields: programFields,
    },
  };
  // Prerequisites and corequisites are courses of the same draft version (checked by the API).
  const requisiteFields: FieldDef[] = (["prerequisites", "corequisites"] as const).map((name) => ({
    name,
    label: t(`fields.${name}`),
    type: "relations",
    endpoint: "/api/v1/curriculum/courses/?version__status=draft",
    optionLabel: "display_name",
    helperText: t("fields.requisitesHint"),
  }));

  const createDraft = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!draftOf) return;
    const label = new FormData(event.currentTarget).get("version_label");
    try {
      await apiRequest(`/api/v1/curriculum/versions/${draftOf.id}/new-draft/`, {
        method: "POST",
        body: { version_label: label },
      });
      setDraftOf(null);
      setRefresh((n) => n + 1);
    } catch (e) {
      fail(e);
    }
  };

  return (
    <>
      <PageHeader title={t("title")} />
      <ResourceList
        title={t("sections.programs")}
        endpoint="/api/v1/curriculum/programs/"
        createPermission="curriculum.add_academicprogram"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "level", label: t("columns.level") },
          { key: "modality", label: t("columns.modality") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={programFields}
      />
      <ResourceList
        title={t("sections.versions")}
        endpoint="/api/v1/curriculum/versions/"
        searchable={false}
        createPermission="curriculum.add_curriculumversion"
        columns={[
          { key: "program", label: t("columns.program") },
          { key: "label", label: t("columns.label") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.versionStatus.${display(row.status)}`)}
              />
            ),
          },
          { key: "effective_from", label: t("columns.effectiveFrom") },
        ]}
        fields={[
          programRelation,
          { name: "label", label: t("columns.label"), type: "text", required: true },
          { name: "effective_from", label: t("columns.effectiveFrom"), type: "date" },
        ]}
        refreshKey={refresh}
        rowActions={[
          {
            label: t("actions.newDraft"),
            visible: (row) => row.status === "published" && can("curriculum.add_curriculumversion"),
            run: (row) => {
              setError(null);
              setDraftOf({ id: display(row.id), label: display(row.label) });
              return Promise.resolve();
            },
          },
          {
            label: t("actions.compare"),
            visible: (row) => row.supersedes !== null && row.supersedes !== undefined,
            run: (row) => {
              setError(null);
              return apiRequest<Comparison>(
                `/api/v1/curriculum/versions/${display(row.id)}/compare/`,
              ).then((c) => setComparison({ ...c, label: display(row.label) }), fail);
            },
          },
          {
            label: t("actions.publish"),
            visible: (row) => row.status === "draft" && can("curriculum.publish_curriculumversion"),
            confirm: (row) => t("common:confirm.publish", { name: display(row.label) }),
            run: (row) =>
              apiRequest(`/api/v1/curriculum/versions/${display(row.id)}/publish/`, {
                method: "POST",
              }),
          },
        ]}
      />
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {draftOf && (
        <section className="cm-section cm-section--narrow" aria-labelledby="new-draft">
          <h2 id="new-draft">{t("draft.title", { label: draftOf.label })}</h2>
          <p className="cm-muted">{t("draft.help")}</p>
          <form className="cm-form" onSubmit={(e) => void createDraft(e)}>
            <TextInput
              id="draft-label"
              labelText={t("columns.label")}
              name="version_label"
              required
              maxLength={60}
            />
            <div className="cm-actions">
              <Button type="submit">{t("draft.submit")}</Button>
              <Button type="button" kind="secondary" onClick={() => setDraftOf(null)}>
                {t("draft.cancel")}
              </Button>
            </div>
          </form>
        </section>
      )}
      {comparison && (
        <section className="cm-section" aria-labelledby="comparison">
          <div className="cm-section__header">
            <h2 id="comparison">{t("compare.title", { label: comparison.label })}</h2>
            <Button type="button" kind="secondary" onClick={() => setComparison(null)}>
              {t("compare.close")}
            </Button>
          </div>
          <dl className="cm-facts">
            <dt>{t("compare.added")}</dt>
            <dd>{comparison.added.join(", ") || "—"}</dd>
            <dt>{t("compare.removed")}</dt>
            <dd>{comparison.removed.join(", ") || "—"}</dd>
            <dt>{t("compare.changed")}</dt>
            <dd>{comparison.changed.length}</dd>
            <dt>{t("compare.credits")}</dt>
            <dd>{comparison.credits.join(" → ")}</dd>
          </dl>
        </section>
      )}
      <ResourceList
        title={t("sections.courses")}
        endpoint="/api/v1/curriculum/courses/"
        createPermission="curriculum.add_course"
        refreshKey={refresh}
        columns={[
          { key: "version", label: t("columns.version") },
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "component", label: t("columns.component") },
          { key: "term", label: t("columns.term") },
          { key: "credits", label: t("columns.credits") },
          { key: "hours", label: t("columns.hours") },
        ]}
        fields={[
          {
            name: "version",
            label: t("columns.version"),
            type: "relation",
            endpoint: "/api/v1/curriculum/versions/?status=draft",
            optionLabel: "label",
            required: true,
            // Courses are added to a draft version (published versions are immutable).
            prerequisite: { label: t("prerequisites.draftVersion") },
          },
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "name_en", label: t("fields.nameEn"), type: "text" },
          { name: "component", label: t("columns.component"), type: "text" },
          { name: "term", label: t("columns.term"), type: "number", required: true },
          { name: "credits", label: t("columns.credits"), type: "number", required: true },
          { name: "hours", label: t("columns.hours"), type: "number" },
          ...requisiteFields,
        ]}
        edit={{ permission: "curriculum.change_course", fields: requisiteFields }}
      />
      <ResourceList
        title={t("sections.reviews")}
        endpoint="/api/v1/curriculum/reviews/"
        createPermission="curriculum.add_curricularreview"
        columns={[
          { key: "program", label: t("columns.program") },
          { key: "title", label: t("columns.title") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag
                status={display(row.status)}
                label={t(`enums.reviewStatus.${display(row.status)}`)}
              />
            ),
          },
          { key: "opened_on", label: t("columns.openedOn") },
          { key: "closed_on", label: t("columns.closedOn") },
        ]}
        fields={[
          programRelation,
          { name: "title", label: t("columns.title"), type: "text", required: true },
          { name: "opened_on", label: t("columns.openedOn"), type: "date", required: true },
          { name: "findings", label: t("fields.findings"), type: "textarea" },
          { name: "recommendations", label: t("fields.recommendations"), type: "textarea" },
          { name: "decision", label: t("fields.decision"), type: "textarea" },
        ]}
      />
    </>
  );
}
