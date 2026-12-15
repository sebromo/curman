import { Button, Select, SelectItem } from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";

import { BASE, listVersions } from "./api";
import type { CurriculumVersion } from "./api";
import Catalogs from "./Catalogs";
import CourseDesign from "./CourseDesign";
import Reports from "./Reports";
import { PageHeader } from "@/design-system";

const SCOPES = ["program", "course"];

interface CopySummary {
  outcomes: number;
  mappings: number;
  units: number;
  indicators: number;
  contents: number;
  instruments: number;
  skipped: string[];
}

export default function LearningOutcomesPage() {
  const { t } = useTranslation("outcomes");
  const { can } = useAccess();
  const [versions, setVersions] = useState<CurriculumVersion[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    listVersions().then(
      (all) => {
        if (active) setVersions(all);
      },
      (e: unknown) => {
        if (active) setError(e instanceof ApiError ? e.message : t("errors.load"));
      },
    );
    return () => {
      active = false;
    };
  }, [t]);

  const version = versions?.find((v) => v.id === selected) ?? null;
  const label = (v: CurriculumVersion) =>
    `${v.label} — ${t(`enums.versionStatus.${v.status}`)} (#${v.program})`;
  const q = selected === null ? "" : `curriculum_version=${selected}`;

  const copy = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const from = new FormData(event.currentTarget).get("from_version");
    if (!from || selected === null) return;
    setError(null);
    try {
      const summary = await apiRequest<CopySummary>(`${BASE}/outcomes/copy/`, {
        method: "POST",
        body: { from_version: Number(from), to_version: selected },
      });
      setMessage(t("copy.done", { ...summary }));
      setRefresh((n) => n + 1);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("errors.generic"));
    }
  };

  return (
    <>
      <PageHeader title={t("title")} description={t("intro")} />
      <section className="cm-section">
        <div className="cm-field">
          {versions === null && !error ? (
            <p className="cm-muted">{t("loading")}</p>
          ) : versions && versions.length === 0 ? (
            <p className="cm-muted">{t("emptyVersions")}</p>
          ) : (
            <Select
              id="outcome-version"
              labelText={t("fields.curriculumVersion")}
              value={selected ?? ""}
              onChange={(e) => {
                setMessage(null);
                setSelected(e.target.value ? Number(e.target.value) : null);
              }}
            >
              <SelectItem value="" text={t("selectVersion")} />
              {(versions ?? []).map((v) => (
                <SelectItem key={v.id} value={v.id} text={label(v)} />
              ))}
            </Select>
          )}
        </div>
        {version && version.status !== "draft" && <p className="cm-warning">{t("readOnly")}</p>}
        {error && (
          <p className="cm-error" role="alert">
            {error}
          </p>
        )}
        {message && <p role="status">{message}</p>}
        {version && version.status === "draft" && can("learning_outcomes.add_learningoutcome") && (
          <form className="cm-form cm-form--compact" onSubmit={(e) => void copy(e)}>
            <Select id="copy-from" labelText={t("copy.from")} name="from_version" required>
              <SelectItem value="" text={t("selectVersion")} />
              {(versions ?? [])
                .filter((v) => v.id !== version.id && v.program === version.program)
                .map((v) => (
                  <SelectItem key={v.id} value={v.id} text={label(v)} />
                ))}
            </Select>
            <div className="cm-actions">
              <Button type="submit">{t("copy.submit")}</Button>
            </div>
          </form>
        )}
      </section>

      {selected !== null && (
        <>
          <ResourceList
            title={t("sections.outcomes")}
            endpoint={`${BASE}/outcomes/?${q}`}
            createPermission="learning_outcomes.add_learningoutcome"
            fixedValues={{ curriculum_version: selected }}
            refreshKey={refresh}
            columns={[
              { key: "code", label: t("columns.code") },
              {
                key: "scope",
                label: t("columns.scope"),
                render: (row) => t(`enums.scope.${display(row.scope)}`),
              },
              { key: "description", label: t("columns.description") },
              { key: "target", label: t("columns.target") },
              { key: "is_active", label: t("columns.active") },
            ]}
            fields={[
              { name: "code", label: t("columns.code"), type: "text", required: true },
              {
                name: "scope",
                label: t("columns.scope"),
                type: "select",
                required: true,
                options: SCOPES.map((value) => ({ value, label: t(`enums.scope.${value}`) })),
              },
              {
                name: "description",
                label: t("columns.description"),
                type: "textarea",
                required: true,
              },
              { name: "description_en", label: t("fields.descriptionEn"), type: "textarea" },
              {
                name: "course",
                label: t("columns.course"),
                type: "relation",
                endpoint: `/api/v1/curriculum/courses/?version=${selected}`,
                emptyMessage: t("fields.courseHint"),
              },
              { name: "target", label: t("columns.target"), type: "number" },
            ]}
          />
          <ResourceList
            title={t("sections.mappings")}
            endpoint={`${BASE}/mappings/?course_outcome__${q}`}
            searchable={false}
            createPermission="learning_outcomes.add_outcomemapping"
            refreshKey={refresh}
            columns={[
              { key: "course_outcome", label: t("columns.courseOutcome") },
              { key: "program_outcome", label: t("columns.programOutcome") },
              { key: "level", label: t("columns.level") },
            ]}
            fields={[
              {
                name: "course_outcome",
                label: t("columns.courseOutcome"),
                type: "relation",
                endpoint: `${BASE}/outcomes/?${q}&scope=course`,
                optionLabel: "code",
                required: true,
              },
              {
                name: "program_outcome",
                label: t("columns.programOutcome"),
                type: "relation",
                endpoint: `${BASE}/outcomes/?${q}&scope=program`,
                optionLabel: "code",
                required: true,
              },
              {
                name: "level",
                label: t("columns.level"),
                type: "relation",
                endpoint: `${BASE}/levels/?is_active=true`,
                required: true,
              },
            ]}
          />
          <ResourceList
            title={t("sections.alignments")}
            endpoint={`${BASE}/alignments/?outcome__${q}`}
            searchable={false}
            createPermission="learning_outcomes.add_outcomealignment"
            columns={[
              { key: "outcome_code", label: t("columns.outcome") },
              { key: "node_code", label: t("columns.node") },
              { key: "node_name", label: t("columns.nodeName") },
              { key: "rationale", label: t("columns.rationale") },
            ]}
            fields={[
              {
                name: "outcome",
                label: t("columns.outcome"),
                type: "relation",
                endpoint: `${BASE}/outcomes/?${q}`,
                optionLabel: "code",
                required: true,
              },
              {
                name: "framework_node",
                label: t("columns.node"),
                type: "relation",
                endpoint: "/api/v1/regulatory/nodes/",
                required: true,
              },
              { name: "rationale", label: t("columns.rationale"), type: "textarea" },
            ]}
          />
          <ResourceList
            title={t("sections.assessments")}
            endpoint={`${BASE}/assessments/?outcome__${q}`}
            searchable={false}
            createPermission="learning_outcomes.add_outcomeassessment"
            refreshKey={refresh}
            columns={[
              { key: "outcome", label: t("columns.outcome") },
              { key: "period", label: t("columns.period") },
              { key: "method", label: t("columns.method") },
              { key: "result", label: t("columns.result") },
              { key: "students_assessed", label: t("columns.assessed") },
              { key: "students_achieved", label: t("columns.achieved") },
            ]}
            fields={[
              {
                name: "outcome",
                label: t("columns.outcome"),
                type: "relation",
                endpoint: `${BASE}/outcomes/?${q}`,
                optionLabel: "code",
                required: true,
              },
              { name: "period", label: t("columns.period"), type: "text", required: true },
              { name: "method", label: t("columns.method"), type: "text", required: true },
              { name: "result", label: t("columns.result"), type: "number" },
              { name: "students_assessed", label: t("columns.assessed"), type: "number" },
              { name: "students_achieved", label: t("columns.achieved"), type: "number" },
              { name: "observations", label: t("columns.observations"), type: "textarea" },
            ]}
          />
          {version && (
            <CourseDesign
              key={`${version.id}-${refresh}`}
              version={version.id}
              editable={version.status === "draft"}
            />
          )}
          <Reports key={`${selected}-${refresh}`} version={selected} />
        </>
      )}

      <ResourceList
        title={t("sections.levels")}
        endpoint={`${BASE}/levels/`}
        searchable={false}
        createPermission="learning_outcomes.add_contributionlevel"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "value", label: t("columns.value") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          { name: "name_en", label: t("fields.nameEn"), type: "text" },
          { name: "value", label: t("columns.value"), type: "number", required: true },
        ]}
      />
      <Catalogs />
    </>
  );
}
