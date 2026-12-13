import { ArrowRight } from "@carbon/icons-react";
import { Button, ProgressBar } from "@carbon/react";
import { useId } from "react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, useParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, PageHeader, StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import Prerequisites, { StatusIcon } from "@/shared/components/Prerequisites";
import ResourceList, { display } from "@/shared/components/ResourceList";
import {
  COMMITTEE_TYPES,
  MEMBERSHIP_ROLES,
  PERSON_TYPES,
  useInstitutionRelations,
} from "@/shared/institution/relations";
import {
  INSTITUTION_PATH,
  SECTION_OF_AREA,
  blockingPrerequisites,
  pendingMandatory,
  sectionPath,
  useSetupStatus,
} from "@/shared/institution/setup";
import type { SetupArea } from "@/shared/institution/setup";

import { InstitutionProfileForm, PeriodsPanel } from "./InstitutionPanel";
import UnitTypesPanel from "./UnitTypesPanel";

/** Translation key of each area's name and purpose (`hub.areas.<area>.*`). */
const areaKey = (code: string) => `hub.areas.${code}`;

/**
 * The institution's foundational information in one place, in the order it builds on itself:
 * identity, unit types, structure and periods (needed by every module), then people and
 * committees. Each section shows its state; a section whose base is missing shows what it needs
 * instead of an unusable form. Functional modules only consume this information.
 */
export default function InstitutionPage() {
  const { t } = useTranslation("organization");
  // Routed as "institution/*": the first segment after it names the section.
  const section = (useParams()["*"] ?? "").split("/")[0] ?? "";
  const { areas, failed, reload } = useSetupStatus();
  const navId = useId();

  // Visible sections: those the user may see or configure.
  // The profile is public (it brands the sign-in page): it is a section only for its editors.
  const visible = (areas ?? []).filter((a) =>
    a.code === "institution" ? a.can_add : a.can_view || a.can_add,
  );
  const current = visible.find((a) => SECTION_OF_AREA[a.code] === section);

  return (
    <>
      <PageHeader title={t("hub.title")} description={t("hub.description")} />
      {failed && <Notice>{t("loadFailed")}</Notice>}
      {!areas && !failed && <LoadingState />}
      {areas && (
        <div className="cm-hub">
          <nav className="cm-hub__nav" aria-labelledby={navId}>
            <h2 id={navId} className="cm-visually-hidden">
              {t("hub.sectionsLabel")}
            </h2>
            <ol className="cm-hub__steps">
              <li>
                <NavLink
                  end
                  to={INSTITUTION_PATH}
                  className="cm-hub__step"
                  aria-current={section === "" ? "page" : undefined}
                >
                  <span aria-hidden="true" />
                  <span>{t("hub.overview")}</span>
                </NavLink>
              </li>
              {(["essential", "recommended"] as const).map((group) => {
                const items = visible.filter((a) => a.mandatory === (group === "essential"));
                if (items.length === 0) return null;
                return [
                  <li key={group} className="cm-hub__group" aria-hidden="true">
                    {t(`hub.groups.${group}`)}
                  </li>,
                  ...items.map((area) => (
                    <li key={area.code}>
                      <NavLink
                        to={sectionPath(area.code)}
                        className="cm-hub__step"
                        aria-current={current?.code === area.code ? "page" : undefined}
                      >
                        <span className="cm-hub__number">{visible.indexOf(area) + 1}</span>
                        <span>{t(`${areaKey(area.code)}.title`)}</span>
                        <StatusIcon status={statusOf(area, areas)} />
                      </NavLink>
                    </li>
                  )),
                ];
              })}
            </ol>
          </nav>
          <div>
            {section === "" || !current ? (
              <Overview areas={visible} all={areas} />
            ) : (
              <SectionContent area={current} areas={areas} onChanged={reload} />
            )}
          </div>
        </div>
      )}
    </>
  );
}

/** State shown for a section: locked while its base is missing, otherwise its own state. */
function statusOf(area: SetupArea, areas: SetupArea[]) {
  if (area.status !== "complete" && blockingPrerequisites(area, areas).length > 0) {
    return "locked" as const;
  }
  return area.status;
}

function Overview({ areas, all }: { areas: SetupArea[]; all: SetupArea[] }) {
  const { t } = useTranslation("organization");
  const mandatory = areas.filter((a) => a.mandatory && a.status !== "no_permission");
  const done = mandatory.filter((a) => a.status === "complete").length;
  const next = pendingMandatory(areas).find(
    (a) => a.can_add && blockingPrerequisites(a, all).length === 0,
  );
  return (
    <div className="cm-setup">
      {mandatory.length > 0 && (
        <div className="cm-setup__progress">
          <ProgressBar
            label={t("hub.progress", { done, total: mandatory.length })}
            value={done}
            max={mandatory.length}
            status={done === mandatory.length ? "finished" : "active"}
          />
        </div>
      )}
      {next && (
        <div>
          <Button as={Link} to={sectionPath(next.code)} renderIcon={ArrowRight}>
            {t("hub.continueWith", { section: t(`${areaKey(next.code)}.title`) })}
          </Button>
        </div>
      )}
      <ol className="cm-setup__grid">
        {areas.map((area, index) => {
          const locked = blockingPrerequisites(area, all);
          return (
            <li key={area.code}>
              <article className={`cm-setup__card${area === next ? " is-next" : ""}`}>
                <div className="cm-setup__card-head">
                  <StatusIcon status={statusOf(area, all)} />
                  <h3>
                    {index + 1}. {t(`${areaKey(area.code)}.title`)}
                  </h3>
                </div>
                <p className="cm-setup__purpose">{t(`${areaKey(area.code)}.purpose`)}</p>
                <div className="cm-setup__meta">
                  <StatusTag
                    status={
                      locked.length > 0 && area.status !== "complete" ? "locked" : area.status
                    }
                    label={
                      locked.length > 0 && area.status !== "complete"
                        ? t("hub.status.locked", {
                            section: t(`${areaKey(locked[0]?.code ?? "")}.title`),
                          })
                        : t(`hub.status.${area.status}`, { count: area.active ?? 0 })
                    }
                  />
                  <Button
                    as={Link}
                    to={sectionPath(area.code)}
                    size="sm"
                    kind={area === next ? "primary" : "ghost"}
                    aria-label={t("hub.open", { section: t(`${areaKey(area.code)}.title`) })}
                  >
                    {area.status === "complete" ? t("hub.manage") : t("hub.configure")}
                  </Button>
                </div>
              </article>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function SectionContent({
  area,
  areas,
  onChanged,
}: {
  area: SetupArea;
  areas: SetupArea[];
  onChanged: () => void;
}) {
  const { t } = useTranslation("organization");
  const blockers = blockingPrerequisites(area, areas);
  if (blockers.length > 0) {
    return (
      <Prerequisites
        action={t(`${areaKey(area.code)}.title`)}
        items={blockers.map((b) => ({
          key: b.code,
          label: t(`${areaKey(b.code)}.title`),
          status: b.status,
          to: b.can_view || b.can_add ? sectionPath(b.code) : undefined,
        }))}
      />
    );
  }
  const sections: Record<string, ReactNode> = {
    institution: <InstitutionProfileForm onChanged={onChanged} />,
    unit_types: <UnitTypesPanel onChanged={onChanged} />,
    units: <UnitsSection onChanged={onChanged} />,
    periods: <PeriodsPanel onChanged={onChanged} />,
    people: <PeopleSection onChanged={onChanged} />,
    committees: <CommitteesSection onChanged={onChanged} />,
  };
  return <>{sections[area.code]}</>;
}

function UnitsSection({ onChanged }: { onChanged: () => void }) {
  const { t } = useTranslation("organization");
  const relations = useInstitutionRelations();
  return (
    <ResourceList
      title={t("sections.units")}
      endpoint="/api/v1/organization/units/"
      createPermission="organization.add_organizationalunit"
      onChanged={onChanged}
      columns={[
        { key: "code", label: t("columns.code") },
        { key: "name", label: t("columns.name") },
        { key: "is_active", label: t("columns.active") },
      ]}
      fields={relations.unitFields()}
      rowActions={[
        {
          label: t("actions.deactivate"),
          visible: (row) => row.is_active === true,
          confirm: (row) => t("confirm.deactivateUnit", { name: display(row.name) }),
          run: (row) =>
            apiRequest(`/api/v1/organization/units/${display(row.id)}/deactivate/`, {
              method: "POST",
            }),
        },
      ]}
    />
  );
}

function PeopleSection({ onChanged }: { onChanged: () => void }) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const relations = useInstitutionRelations();
  return (
    <>
      <ResourceList
        title={t("sections.people")}
        endpoint="/api/v1/organization/people/"
        createPermission="organization.add_person"
        onChanged={onChanged}
        columns={[
          { key: "last_name", label: t("columns.lastName") },
          { key: "first_name", label: t("columns.firstName") },
          {
            key: "person_type",
            label: t("columns.personType"),
            render: (row) =>
              PERSON_TYPES.includes(display(row.person_type))
                ? t(`enums.personType.${display(row.person_type)}`)
                : display(row.person_type),
          },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={relations.personFields()}
      />
      {can("organization.view_appointment") && (
        <ResourceList
          title={t("sections.appointments")}
          endpoint="/api/v1/organization/appointments/"
          createPermission="organization.add_appointment"
          searchable={false}
          columns={[
            { key: "person_label", label: t("fields.person") },
            { key: "unit_label", label: t("fields.unit") },
            { key: "position", label: t("columns.position") },
            { key: "start_date", label: t("columns.startDate") },
            { key: "end_date", label: t("columns.endDate") },
          ]}
          fields={[
            relations.person({ activeOnly: true }),
            relations.unit({ activeOnly: true }),
            { name: "position", label: t("columns.position"), type: "text", required: true },
            { name: "start_date", label: t("columns.startDate"), type: "date", required: true },
            { name: "end_date", label: t("columns.endDate"), type: "date" },
          ]}
        />
      )}
    </>
  );
}

function CommitteesSection({ onChanged }: { onChanged: () => void }) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const relations = useInstitutionRelations();
  return (
    <>
      <ResourceList
        title={t("sections.committees")}
        endpoint="/api/v1/organization/committees/"
        createPermission="organization.add_committee"
        onChanged={onChanged}
        columns={[
          { key: "name", label: t("columns.name") },
          {
            key: "committee_type",
            label: t("columns.committeeType"),
            render: (row) =>
              COMMITTEE_TYPES.includes(display(row.committee_type))
                ? t(`enums.committeeType.${display(row.committee_type)}`)
                : display(row.committee_type),
          },
          { key: "is_active", label: t("columns.active") },
        ]}
        fields={relations.committeeFields()}
      />
      {can("organization.view_committeemembership") && (
        <ResourceList
          title={t("sections.memberships")}
          endpoint="/api/v1/organization/memberships/"
          createPermission="organization.add_committeemembership"
          searchable={false}
          columns={[
            { key: "committee_label", label: t("fields.committee") },
            { key: "person_label", label: t("fields.person") },
            {
              key: "role",
              label: t("columns.role"),
              render: (row) => t(`enums.membershipRole.${display(row.role)}`),
            },
            { key: "start_date", label: t("columns.startDate") },
            { key: "end_date", label: t("columns.endDate") },
          ]}
          fields={[
            relations.committee({ activeOnly: true }),
            relations.person({ activeOnly: true }),
            {
              name: "role",
              label: t("columns.role"),
              type: "select",
              required: true,
              options: relations.options("membershipRole", MEMBERSHIP_ROLES),
            },
            { name: "start_date", label: t("columns.startDate"), type: "date", required: true },
            { name: "end_date", label: t("columns.endDate"), type: "date" },
          ]}
        />
      )}
    </>
  );
}
