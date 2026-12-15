import { Select, SelectItem } from "@carbon/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, apiRequest } from "@/shared/api/client";
import { queryClient } from "@/shared/api/query";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { EditConfig, FieldDef, Row, RowAction } from "@/shared/components/ResourceList";

import { BASE, listCourses } from "./api";
import Rubric from "./Rubric";

const DIMENSIONS = ["knowledge", "skills", "attitudes", "responsibility", "autonomy"];
const INSTRUMENT_TYPES = ["rubric", "test", "checklist", "observation_guide", "other"];

/**
 * Design of one course of a curriculum version. Hierarchy: learning units contain performance
 * indicators; assessment instruments contain criteria, and criteria have one descriptor per
 * mastery level. Associations: course outcomes ↔ units, indicators ↔ learning content,
 * criteria ↔ indicators. Everything here is editable only while the version is a draft.
 */
export default function CourseDesign({
  version,
  editable,
}: {
  version: number;
  editable: boolean;
}) {
  const { t } = useTranslation("outcomes");
  const [course, setCourse] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const query = useQuery(
    { queryKey: ["outcomes-courses", version], queryFn: () => listCourses(version) },
    queryClient,
  );
  const courses = query.data ?? null;
  const error = query.isError
    ? query.error instanceof ApiError
      ? query.error.message
      : t("errors.generic")
    : null;

  const changed = () => setRefresh((n) => n + 1);

  /** Edit and delete actions of a design list, offered only while the version is a draft. */
  const manage = (path: string, model: string, fields: FieldDef[]) => {
    const edit: EditConfig = {
      fields,
      permission: `learning_outcomes.change_${model}`,
      visible: () => editable,
    };
    const remove: RowAction = {
      label: t("actions.delete"),
      danger: true,
      visible: () => editable,
      confirm: () => t("actions.confirmDelete"),
      run: (row: Row) =>
        apiRequest(`${BASE}/${path}/${display(row.id)}/`, { method: "DELETE" }).finally(changed),
    };
    return { edit, rowActions: [remove] };
  };

  const c = course === null ? "" : String(course);
  const unitFields: FieldDef[] = [
    { name: "code", label: t("columns.code"), type: "text", required: true },
    { name: "name", label: t("columns.name"), type: "text", required: true },
    { name: "name_en", label: t("fields.nameEn"), type: "text" },
    { name: "description", label: t("columns.description"), type: "textarea" },
    { name: "position", label: t("columns.position"), type: "number" },
    {
      name: "outcomes",
      label: t("columns.outcomesDeveloped"),
      type: "relations",
      endpoint: `${BASE}/outcomes/?course=${c}&scope=course`,
      optionLabel: "code",
    },
  ];
  const contentFields: FieldDef[] = [
    { name: "title", label: t("columns.title"), type: "text", required: true },
    { name: "title_en", label: t("fields.titleEn"), type: "text" },
    { name: "description", label: t("columns.description"), type: "textarea" },
    {
      name: "dimension",
      label: t("columns.dimension"),
      type: "select",
      options: DIMENSIONS.map((value) => ({ value, label: t(`enums.dimension.${value}`) })),
    },
    { name: "position", label: t("columns.position"), type: "number" },
  ];
  const indicatorFields: FieldDef[] = [
    {
      name: "unit",
      label: t("columns.unit"),
      type: "relation",
      endpoint: `${BASE}/units/?course=${c}`,
      optionLabel: "display_name",
      required: true,
    },
    { name: "code", label: t("columns.code"), type: "text", required: true },
    { name: "statement", label: t("columns.statement"), type: "textarea", required: true },
    { name: "statement_en", label: t("fields.statementEn"), type: "textarea" },
    { name: "position", label: t("columns.position"), type: "number" },
    {
      name: "contents",
      label: t("columns.contents"),
      type: "relations",
      endpoint: `${BASE}/content/?course=${c}`,
      optionLabel: "title",
    },
  ];
  const instrumentFields: FieldDef[] = [
    { name: "name", label: t("columns.name"), type: "text", required: true },
    { name: "name_en", label: t("fields.nameEn"), type: "text" },
    {
      name: "instrument_type",
      label: t("columns.instrumentType"),
      type: "select",
      required: true,
      options: INSTRUMENT_TYPES.map((value) => ({
        value,
        label: t(`enums.instrumentType.${value}`),
      })),
    },
    {
      name: "method",
      label: t("columns.assessmentMethod"),
      type: "relation",
      endpoint: `${BASE}/assessment-methods/?is_active=true`,
    },
    {
      name: "scale",
      label: t("columns.scale"),
      type: "relation",
      endpoint: `${BASE}/mastery-scales/?is_active=true`,
    },
    { name: "description", label: t("columns.description"), type: "textarea" },
    { name: "position", label: t("columns.position"), type: "number" },
  ];
  const criterionFields: FieldDef[] = [
    {
      name: "instrument",
      label: t("columns.instrument"),
      type: "relation",
      endpoint: `${BASE}/instruments/?course=${c}`,
      required: true,
    },
    { name: "statement", label: t("columns.statement"), type: "textarea", required: true },
    { name: "statement_en", label: t("fields.statementEn"), type: "textarea" },
    { name: "position", label: t("columns.position"), type: "number" },
    {
      name: "indicators",
      label: t("columns.indicators"),
      type: "relations",
      endpoint: `${BASE}/performance-indicators/?unit__course=${c}`,
      optionLabel: "display_name",
    },
  ];
  const descriptorFields: FieldDef[] = [
    {
      name: "criterion",
      label: t("columns.criterion"),
      type: "relation",
      endpoint: `${BASE}/criteria/?instrument__course=${c}`,
      optionLabel: "display_name",
      required: true,
    },
    {
      name: "level",
      label: t("columns.masteryLevel"),
      type: "relation",
      endpoint: `${BASE}/mastery-levels/?is_active=true`,
      optionLabel: "display_name",
      required: true,
      helperText: t("fields.noScale"),
    },
    { name: "description", label: t("columns.levelDescription"), type: "textarea", required: true },
    { name: "description_en", label: t("fields.descriptionEn"), type: "textarea" },
  ];

  return (
    <>
      <section className="cm-section" aria-labelledby="course-design">
        <h2 id="course-design">{t("sections.courseDesign")}</h2>
        <p className="cm-muted">{t("descriptions.courseDesign")}</p>
        {error && (
          <p className="cm-error" role="alert">
            {error}
          </p>
        )}
        {courses === null && !error ? (
          <p className="cm-muted">{t("loading")}</p>
        ) : courses && courses.length === 0 ? (
          <p className="cm-muted">{t("fields.emptyCourses")}</p>
        ) : (
          <div className="cm-field">
            <Select
              id="design-course"
              labelText={t("columns.course")}
              value={course ?? ""}
              onChange={(e) => setCourse(e.target.value ? Number(e.target.value) : null)}
            >
              <SelectItem value="" text={t("fields.selectCourse")} />
              {(courses ?? []).map((item) => (
                <SelectItem key={item.id} value={item.id} text={`${item.code} ${item.name}`} />
              ))}
            </Select>
          </div>
        )}
      </section>
      {course !== null && (
        <>
          <ResourceList
            title={t("sections.units")}
            endpoint={`${BASE}/units/?course=${c}`}
            createPermission="learning_outcomes.add_learningunit"
            fixedValues={{ course }}
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "code", label: t("columns.code") },
              { key: "name", label: t("columns.name") },
              { key: "position", label: t("columns.position") },
              {
                key: "outcomes",
                label: t("columns.outcomesDeveloped"),
                sortable: false,
                render: (row) => (Array.isArray(row.outcomes) ? row.outcomes.length : 0),
              },
            ]}
            fields={unitFields}
            {...manage("units", "learningunit", unitFields)}
          />
          <ResourceList
            title={t("sections.indicators")}
            description={t("descriptions.indicators")}
            endpoint={`${BASE}/performance-indicators/?unit__course=${c}`}
            createPermission="learning_outcomes.add_performanceindicator"
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "unit_code", label: t("columns.unit"), sortable: false },
              { key: "code", label: t("columns.code") },
              { key: "statement", label: t("columns.statement") },
              {
                key: "contents",
                label: t("columns.contents"),
                sortable: false,
                render: (row) => (Array.isArray(row.contents) ? row.contents.length : 0),
              },
            ]}
            fields={indicatorFields}
            {...manage("performance-indicators", "performanceindicator", indicatorFields)}
          />
          <ResourceList
            title={t("sections.content")}
            description={t("descriptions.content")}
            endpoint={`${BASE}/content/?course=${c}`}
            createPermission="learning_outcomes.add_learningcontent"
            fixedValues={{ course }}
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "title", label: t("columns.title") },
              {
                key: "dimension",
                label: t("columns.dimension"),
                render: (row) =>
                  row.dimension ? t(`enums.dimension.${display(row.dimension)}`) : "—",
              },
              { key: "position", label: t("columns.position") },
            ]}
            fields={contentFields}
            {...manage("content", "learningcontent", contentFields)}
          />
          <ResourceList
            title={t("sections.instruments")}
            endpoint={`${BASE}/instruments/?course=${c}`}
            createPermission="learning_outcomes.add_assessmentinstrument"
            fixedValues={{ course }}
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "name", label: t("columns.name") },
              {
                key: "instrument_type",
                label: t("columns.instrumentType"),
                render: (row) => t(`enums.instrumentType.${display(row.instrument_type)}`),
              },
              { key: "method", label: t("columns.assessmentMethod") },
              { key: "scale", label: t("columns.scale") },
            ]}
            fields={instrumentFields}
            {...manage("instruments", "assessmentinstrument", instrumentFields)}
          />
          <ResourceList
            title={t("sections.criteria")}
            endpoint={`${BASE}/criteria/?instrument__course=${c}`}
            createPermission="learning_outcomes.add_assessmentcriterion"
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "instrument_name", label: t("columns.instrument"), sortable: false },
              { key: "statement", label: t("columns.statement") },
              {
                key: "indicators",
                label: t("columns.indicators"),
                sortable: false,
                render: (row) => (Array.isArray(row.indicators) ? row.indicators.length : 0),
              },
            ]}
            fields={criterionFields}
            {...manage("criteria", "assessmentcriterion", criterionFields)}
          />
          <ResourceList
            title={t("sections.descriptors")}
            description={t("descriptions.descriptors")}
            endpoint={`${BASE}/descriptors/?criterion__instrument__course=${c}`}
            searchable={false}
            createPermission="learning_outcomes.add_criteriondescriptor"
            refreshKey={refresh}
            onChanged={changed}
            columns={[
              { key: "criterion", label: t("columns.criterion") },
              { key: "level_name", label: t("columns.masteryLevel"), sortable: false },
              { key: "description", label: t("columns.levelDescription") },
            ]}
            fields={descriptorFields}
            {...manage("descriptors", "criteriondescriptor", descriptorFields)}
          />
          <Rubric course={course} revision={refresh} />
        </>
      )}
    </>
  );
}
