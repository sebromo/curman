import { useTranslation } from "react-i18next";

import ResourceList from "@/shared/components/ResourceList";
import type { FieldOption } from "@/shared/components/ResourceList";
import { apiRequest } from "@/shared/api/client";

import UnitTypesPanel from "./UnitTypesPanel";
import { PageHeader } from "@/design-system";

const PERSON_TYPES = [
  "teacher",
  "academic_director",
  "program_coordinator",
  "department_director",
  "administrative",
  "academic_support",
  "other",
];
const COMMITTEE_TYPES = [
  "academic",
  "curriculum",
  "self_evaluation",
  "accreditation",
  "quality",
  "academic_support",
  "working_group",
  "special_commission",
  "other",
];

export default function OrganizationPage() {
  const { t } = useTranslation("organization");
  const options = (group: string, values: string[]): FieldOption[] =>
    values.map((value) => ({ value, label: t(`enums.${group}.${value}`) }));

  return (
    <>
      <PageHeader title={t("title")} />
      <UnitTypesPanel />
      <ResourceList
        title={t("sections.units")}
        endpoint="/api/v1/organization/units/"
        createPermission="organization.add_organizationalunit"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
          {
            name: "type",
            label: t("fields.unitType"),
            type: "relation",
            endpoint: "/api/v1/organization/unit-types/?is_active=true",
            emptyMessage: t("unitTypes.noActiveTypes"),
            required: true,
          },
          {
            name: "parent",
            label: t("fields.parent"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
          },
        ]}
        rowActions={[
          {
            label: t("actions.deactivate"),
            visible: (row) => row.is_active === true,
            run: (row) =>
              apiRequest(`/api/v1/organization/units/${String(row.id)}/deactivate/`, {
                method: "POST",
              }),
          },
        ]}
      />
      <ResourceList
        title={t("sections.people")}
        endpoint="/api/v1/organization/people/"
        createPermission="organization.add_person"
        columns={[
          { key: "last_name", label: t("columns.lastName") },
          { key: "first_name", label: t("columns.firstName") },
          { key: "person_type", label: t("columns.personType") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "first_name", label: t("columns.firstName"), type: "text", required: true },
          { name: "last_name", label: t("columns.lastName"), type: "text", required: true },
          {
            name: "person_type",
            label: t("columns.personType"),
            type: "select",
            required: true,
            options: options("personType", PERSON_TYPES),
          },
        ]}
      />
      <ResourceList
        title={t("sections.committees")}
        endpoint="/api/v1/organization/committees/"
        createPermission="organization.add_committee"
        columns={[
          { key: "name", label: t("columns.name") },
          { key: "committee_type", label: t("columns.committeeType") },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={[
          { name: "name", label: t("columns.name"), type: "text", required: true },
          {
            name: "committee_type",
            label: t("columns.committeeType"),
            type: "select",
            required: true,
            options: options("committeeType", COMMITTEE_TYPES),
          },
          {
            name: "responsible_unit",
            label: t("fields.responsibleUnit"),
            type: "relation",
            endpoint: "/api/v1/organization/units/",
            required: true,
          },
        ]}
      />
    </>
  );
}
