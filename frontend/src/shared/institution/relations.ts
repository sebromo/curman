import { useTranslation } from "react-i18next";

import type { FieldDef, FieldOption } from "@/shared/components/ResourceList";

import { sectionPath } from "./setup";

/**
 * Relation fields to foundational institutional records (organizational units, unit types,
 * people, committees), shared by every module so they behave the same everywhere: the same
 * endpoint, the creation of a missing record from the form (with the same fields and the same
 * API as the institution screens) and the way to the institution section that manages them.
 */

export const PERSON_TYPES = [
  "teacher",
  "academic_director",
  "program_coordinator",
  "department_director",
  "administrative",
  "academic_support",
  "other",
];

export const COMMITTEE_TYPES = [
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

export const MEMBERSHIP_ROLES = ["member", "chair", "secretary", "advisor"];

const ORG = "/api/v1/organization";

interface RelationOptions {
  /** Payload property; defaults to the conventional one ("unit", "person"…). */
  name?: string;
  label?: string;
  required?: boolean;
  /** Offer only active records (the endpoint's eligibility filter). */
  activeOnly?: boolean;
}

export function useInstitutionRelations() {
  const { t } = useTranslation("organization");
  const options = (group: string, values: string[]): FieldOption[] =>
    values.map((value) => ({ value, label: t(`enums.${group}.${value}`) }));

  function unitType(o: RelationOptions = {}): FieldDef {
    return {
      name: o.name ?? "type",
      label: o.label ?? t("fields.unitType"),
      type: "relation",
      required: o.required ?? true,
      endpoint: `${ORG}/unit-types/?is_active=true`,
      create: {
        title: t("entities.unitType"),
        endpoint: `${ORG}/unit-types/`,
        permission: "organization.add_unittype",
        fields: [
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
        ],
      },
      prerequisite: {
        label: t("sections.unitTypes"),
        to: sectionPath("unit_types"),
        permission: "organization.view_unittype",
      },
    };
  }

  /** Fields of a new organizational unit (used by the institution screen and from forms). */
  function unitFields(): FieldDef[] {
    return [
      { name: "code", label: t("columns.code"), type: "text", required: true },
      { name: "name", label: t("columns.name"), type: "text", required: true },
      unitType(),
      {
        name: "parent",
        label: t("fields.parent"),
        type: "relation",
        endpoint: `${ORG}/units/?is_active=true`,
      },
    ];
  }

  function unit(o: RelationOptions = {}): FieldDef {
    return {
      name: o.name ?? "unit",
      label: o.label ?? t("fields.unit"),
      type: "relation",
      required: o.required ?? true,
      endpoint: o.activeOnly ? `${ORG}/units/?is_active=true` : `${ORG}/units/`,
      create: {
        title: t("entities.unit"),
        endpoint: `${ORG}/units/`,
        permission: "organization.add_organizationalunit",
        fields: unitFields(),
      },
      prerequisite: {
        label: t("sections.units"),
        to: sectionPath("units"),
        permission: "organization.view_organizationalunit",
      },
    };
  }

  function personFields(): FieldDef[] {
    return [
      { name: "first_name", label: t("columns.firstName"), type: "text", required: true },
      { name: "last_name", label: t("columns.lastName"), type: "text", required: true },
      {
        name: "person_type",
        label: t("columns.personType"),
        type: "select",
        required: true,
        options: options("personType", PERSON_TYPES),
      },
    ];
  }

  function person(o: RelationOptions = {}): FieldDef {
    return {
      name: o.name ?? "person",
      label: o.label ?? t("fields.person"),
      type: "relation",
      required: o.required ?? true,
      endpoint: o.activeOnly ? `${ORG}/people/?is_active=true` : `${ORG}/people/`,
      optionLabel: "full_name",
      create: {
        title: t("entities.person"),
        endpoint: `${ORG}/people/`,
        permission: "organization.add_person",
        fields: personFields(),
      },
      prerequisite: {
        label: t("sections.people"),
        to: sectionPath("people"),
        permission: "organization.view_person",
      },
    };
  }

  function committeeFields(): FieldDef[] {
    return [
      { name: "name", label: t("columns.name"), type: "text", required: true },
      {
        name: "committee_type",
        label: t("columns.committeeType"),
        type: "select",
        required: true,
        options: options("committeeType", COMMITTEE_TYPES),
      },
      unit({ name: "responsible_unit", label: t("fields.responsibleUnit") }),
    ];
  }

  function committee(o: RelationOptions = {}): FieldDef {
    return {
      name: o.name ?? "committee",
      label: o.label ?? t("fields.committee"),
      type: "relation",
      required: o.required ?? true,
      endpoint: o.activeOnly ? `${ORG}/committees/?is_active=true` : `${ORG}/committees/`,
      create: {
        title: t("entities.committee"),
        endpoint: `${ORG}/committees/`,
        permission: "organization.add_committee",
        fields: committeeFields(),
      },
      prerequisite: {
        label: t("sections.committees"),
        to: sectionPath("committees"),
        permission: "organization.view_committee",
      },
    };
  }

  return { options, unitType, unit, unitFields, person, personFields, committee, committeeFields };
}
