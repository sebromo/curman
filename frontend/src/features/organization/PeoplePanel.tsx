import { Button } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { StatusTag } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { FieldDef, Row, RowAction } from "@/shared/components/ResourceList";
import {
  AccountStatusTag,
  DeliveryNotice,
  accountActions,
  accountOf,
  deliveryOf,
  isAccountStatus,
} from "@/shared/identity/accounts";
import type { DeliveryStatus } from "@/shared/identity/accounts";
import { PERSON_TYPES, useInstitutionRelations } from "@/shared/institution/relations";

import PersonDetails from "./PersonDetails";

type AuthOptions = components["schemas"]["AuthOptions"];
type Page = { count: number };

const PEOPLE = "/api/v1/people/";
const UNLINKED = "/api/v1/users/?without_person=true";

const positionsOf = (row: Row): string[] =>
  Array.isArray(row.positions) ? row.positions.map((p) => display(p)) : [];

/**
 * People and their accounts in one place (the person is the authoritative record). Creating a
 * person can open their account: the e-mail is the username and the account stays pending until
 * its owner activates it from the e-mailed link. The person's status (affiliation) and the
 * account's status (access) are separate, each with its own actions. Accounts that belong to no
 * person (the operator's superuser, legacy accounts) are listed below to register them.
 */
export default function PeoplePanel({ onChanged }: { onChanged: () => void }) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const relations = useInstitutionRelations();
  const [params] = useSearchParams();
  const [refresh, setRefresh] = useState(0);
  const [viewing, setViewing] = useState<Row | null>(null);
  const [delivery, setDelivery] = useState<{ status: DeliveryStatus; email: string } | null>(null);
  const seeAccounts = can("identity.view_user");
  const addAccounts = can("identity.add_user");
  const manageAccounts = can("identity.change_user");
  const options = useApiData<AuthOptions>("/api/v1/auth/options/", t("loadFailed"));
  const unlinked = useApiData<Page>(seeAccounts ? `${UNLINKED}&limit=1` : null, t("loadFailed"));
  const emailEnabled = options.data?.password_reset_enabled ?? false;
  const changed = () => {
    setRefresh((n) => n + 1);
    unlinked.reload();
    onChanged();
  };
  const noteDelivery = (row: Row, status: DeliveryStatus | null) => {
    setDelivery(status ? { status, email: display(row.email) } : null);
  };

  const editFields: FieldDef[] = [
    ...relations.personFields(),
    { name: "institutional_code", label: t("columns.institutionalCode"), type: "text" },
    { name: "email", label: t("columns.email"), type: "email", required: true },
  ];
  const createFields: FieldDef[] = [
    ...editFields,
    ...(can("organization.add_appointment")
      ? [
          relations.unit({
            name: "appointment_unit",
            label: t("people.firstPosition.unit"),
            required: false,
            activeOnly: true,
          }),
          {
            name: "appointment_position",
            label: t("people.firstPosition.position"),
            type: "text" as const,
          },
          {
            name: "appointment_start_date",
            label: t("people.firstPosition.startDate"),
            type: "date" as const,
          },
        ]
      : []),
    ...(addAccounts
      ? [
          { name: "create_account", label: t("people.createAccount"), type: "checkbox" as const },
          {
            name: "preferred_language",
            label: t("people.language"),
            type: "select" as const,
            showWhen: "create_account",
            options: [
              { value: "es", label: t("people.languages.es") },
              { value: "en", label: t("people.languages.en") },
            ],
          },
        ]
      : []),
  ];

  const post = (row: Row, path: string, body?: Row) =>
    apiRequest(`${PEOPLE}${display(row.id)}/${path}/`, { method: "POST", body });
  const status = (row: Row) => accountOf(row)?.status ?? null;

  const actions: RowAction[] = [];
  if (addAccounts) {
    actions.push({
      label: t("people.actions.createAccount"),
      visible: (row) => seeAccounts && accountOf(row) === null && row.is_active === true,
      confirm: (row) => t("people.confirm.createAccount", { email: display(row.email) }),
      run: async (row) => {
        noteDelivery(row, deliveryOf(await post(row, "account", {})));
      },
    });
  }
  if (manageAccounts) {
    actions.push(
      ...accountActions(t, (row) => accountOf(row)?.id ?? null, status, noteDelivery, emailEnabled),
    );
  }
  if (can("organization.change_person")) {
    actions.push(
      {
        label: t("people.actions.deactivate"),
        visible: (row) => row.is_active === true,
        confirm: (row) => t("people.confirm.deactivate", { name: display(row.full_name) }),
        input: { label: t("people.reason"), type: "textarea", required: true },
        run: (row, reason) => post(row, "deactivate", { reason }),
      },
      {
        label: t("people.actions.activate"),
        visible: (row) => row.is_active !== true,
        confirm: (row) => t("people.confirm.activate", { name: display(row.full_name) }),
        run: (row) => post(row, "activate", {}),
      },
    );
  }
  if (can("organization.delete_person")) {
    actions.push({
      label: t("people.actions.delete"),
      visible: (row) => accountOf(row) === null,
      danger: true,
      confirm: (row) => t("people.confirm.delete", { name: display(row.full_name) }),
      run: (row) => apiRequest(`${PEOPLE}${display(row.id)}/`, { method: "DELETE" }),
    });
  }

  return (
    <>
      {delivery && <DeliveryNotice status={delivery.status} email={delivery.email} />}
      <ResourceList
        title={t("sections.people")}
        endpoint={PEOPLE}
        createPermission="organization.add_person"
        refreshKey={refresh}
        initialSearch={params.get("search") ?? ""}
        onChanged={changed}
        onCreated={(created) => {
          const sent = deliveryOf(created);
          const email =
            typeof created === "object" && created !== null && "email" in created
              ? display(created.email)
              : "";
          setDelivery(sent ? { status: sent, email } : null);
        }}
        columns={[
          {
            key: "last_name",
            label: t("columns.lastName"),
            render: (row) => (
              <Button kind="ghost" size="sm" onClick={() => setViewing(row)}>
                {display(row.last_name)}
              </Button>
            ),
          },
          { key: "first_name", label: t("columns.firstName") },
          { key: "email", label: t("columns.email") },
          {
            key: "person_type",
            label: t("columns.personType"),
            render: (row) =>
              PERSON_TYPES.includes(display(row.person_type))
                ? t(`enums.personType.${display(row.person_type)}`)
                : display(row.person_type),
          },
          {
            key: "positions",
            label: t("columns.positions"),
            render: (row) => positionsOf(row).join("; ") || "—",
          },
          {
            key: "is_active",
            label: t("columns.personStatus"),
            render: (row) =>
              row.is_active === true ? (
                <StatusTag status="active" tone="success" label={t("people.personStatus.active")} />
              ) : (
                <StatusTag status="inactive" label={t("people.personStatus.inactive")} />
              ),
          },
          ...(seeAccounts
            ? [
                {
                  key: "account",
                  label: t("columns.account"),
                  render: (row: Row) => <AccountStatusTag status={status(row)} />,
                },
              ]
            : []),
        ]}
        fields={createFields}
        edit={{ fields: editFields, permission: "organization.change_person" }}
        rowActions={actions}
      />
      {viewing && (
        <PersonDetails
          person={viewing}
          positions={positionsOf(viewing)}
          onClose={() => setViewing(null)}
        />
      )}
      {seeAccounts && (unlinked.data?.count ?? 0) > 0 && (
        <ResourceList
          title={t("people.unlinkedTitle")}
          endpoint={UNLINKED}
          searchable={false}
          refreshKey={refresh}
          onChanged={changed}
          columns={[
            { key: "username", label: t("columns.username") },
            {
              key: "status",
              label: t("columns.account"),
              render: (row) => (
                <AccountStatusTag status={isAccountStatus(row.status) ? row.status : null} />
              ),
            },
          ]}
          rowActions={
            can("organization.add_person") && manageAccounts
              ? [
                  {
                    label: t("people.actions.register"),
                    run: () => Promise.resolve(),
                    form: {
                      fields: [
                        {
                          name: "person_type",
                          label: t("columns.personType"),
                          type: "select",
                          required: true,
                          options: relations.options("personType", PERSON_TYPES),
                        },
                        { name: "email", label: t("columns.email"), type: "email", required: true },
                      ],
                      submit: (row, values) =>
                        apiRequest(`${PEOPLE}from-account/`, {
                          method: "POST",
                          body: { ...values, user: row.id },
                        }),
                    },
                  },
                ]
              : undefined
          }
        />
      )}
    </>
  );
}
