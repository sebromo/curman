import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import type { ModuleInfo } from "@/app/AccessContext";
import { FEATURES, isFeatureAvailable } from "@/app/features";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row, RowAction } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";
import {
  AccountStatusTag,
  DeliveryNotice,
  accountActions,
  isAccountStatus,
} from "@/shared/identity/accounts";
import type { DeliveryStatus } from "@/shared/identity/accounts";

import { PageHeader } from "@/design-system";

export function ModulesPanel() {
  const { t, i18n } = useTranslation("administration");
  const { can, reload } = useAccess();
  const [modules, setModules] = useState<ModuleInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const canChange = can("module_registry.change_modulestate");

  useEffect(() => {
    let cancelled = false;
    apiRequest<ModuleInfo[]>("/api/v1/modules/")
      .then((list) => {
        if (!cancelled) setModules(list);
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(caught instanceof ApiError ? caught.message : t("loadFailed"));
      });
    return () => {
      cancelled = true;
    };
  }, [t]);

  async function toggle(module: ModuleInfo) {
    setError(null);
    const action = module.enabled ? "disable" : "enable";
    try {
      setModules(
        await apiRequest<ModuleInfo[]>(`/api/v1/modules/${module.code}/${action}/`, {
          method: "POST",
        }),
      );
      await reload();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("loadFailed"));
    }
  }

  return (
    <section className="cm-section" aria-labelledby="modules-title">
      <h2 id="modules-title">{t("sections.modules")}</h2>
      <p>{t("modulesHelp")}</p>
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      <Table size="sm">
        <TableHead>
          <TableRow>
            <TableHeader scope="col">{t("columns.module")}</TableHeader>
            <TableHeader scope="col">{t("columns.requires")}</TableHeader>
            <TableHeader scope="col">{t("columns.state")}</TableHeader>
            <TableHeader scope="col">{t("columns.actions")}</TableHeader>
          </TableRow>
        </TableHead>
        <TableBody>
          {modules.map((m) => (
            <TableRow key={m.code}>
              <TableCell>{i18n.language.startsWith("en") ? m.name_en : m.name}</TableCell>
              <TableCell>{m.requires.join(", ")}</TableCell>
              <TableCell>
                {m.foundational
                  ? t("state.foundational")
                  : m.enabled
                    ? t("state.enabled")
                    : t("state.disabled")}
              </TableCell>
              <TableCell>
                {canChange && !m.foundational && (
                  <Button kind="tertiary" size="sm" type="button" onClick={() => void toggle(m)}>
                    {m.enabled ? t("actions.disable") : t("actions.enable")}
                  </Button>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

type AuthOptions = components["schemas"]["AuthOptions"];
type Provider = components["schemas"]["OIDCProvider"];

const isRecord = (value: unknown): value is Row => typeof value === "object" && value !== null;
const personOf = (row: Row): Row | null => (isRecord(row.person) ? row.person : null);
const identitiesOf = (row: Row): Row[] =>
  Array.isArray(row.identities) ? row.identities.filter(isRecord) : [];

/**
 * Accounts: access to the platform. Read-only over personal data, which belongs to the person
 * (Institution › People); accounts are opened from there. Here an administrator follows and
 * changes an account's status and its institutional identities.
 */
export function UsersPanel() {
  const { t } = useTranslation("administration");
  const { can } = useAccess();
  const format = useFormatters();
  const [delivery, setDelivery] = useState<{ status: DeliveryStatus; email: string } | null>(null);
  const options = useApiData<AuthOptions>("/api/v1/auth/options/", t("loadFailed"));
  const providers = useApiData<Provider[]>("/api/v1/auth/oidc/providers/", t("loadFailed"));
  const post = (row: Row, path: string, body: Row) =>
    apiRequest(`/api/v1/users/${display(row.id)}/${path}/`, { method: "POST", body });

  const actions: RowAction[] = [];
  if (can("identity.change_user")) {
    actions.push(
      ...accountActions(
        t,
        (row) => display(row.id),
        (row) => (isAccountStatus(row.status) ? row.status : null),
        (row, status) => {
          setDelivery(status ? { status, email: display(personOf(row)?.email) } : null);
        },
        options.data?.password_reset_enabled ?? false,
      ),
    );
    const configured = providers.data ?? [];
    if (configured.length > 0) {
      actions.push({
        label: t("accounts.actions.linkIdentity"),
        run: () => Promise.resolve(),
        form: {
          fields: [
            {
              name: "provider",
              label: t("accounts.provider"),
              type: "select",
              required: true,
              options: configured.map((p) => ({ value: p.code, label: p.name })),
            },
            { name: "subject", label: t("accounts.subject"), type: "text", required: true },
          ],
          submit: (row, values) => post(row, "identities", values),
        },
      });
    }
    actions.push({
      label: t("accounts.actions.revokeIdentity"),
      visible: (row) => identitiesOf(row).some((i) => i.status === "active"),
      danger: true,
      confirm: () => t("accounts.confirm.revokeIdentity"),
      input: (row) => ({
        label: t("accounts.identity"),
        type: "select",
        required: true,
        options: identitiesOf(row)
          .filter((i) => i.status === "active")
          .map((i) => ({ value: display(i.id), label: display(i.provider) })),
      }),
      run: (row, identity) => post(row, "revoke-identity", { identity: Number(identity) }),
    });
  }
  return (
    <>
      {delivery && <DeliveryNotice status={delivery.status} email={delivery.email} />}
      <ResourceList
        title={t("sections.users")}
        endpoint="/api/v1/users/"
        columns={[
          { key: "username", label: t("columns.username") },
          {
            key: "person",
            label: t("columns.person"),
            render: (row) => {
              const person = personOf(row);
              if (!person) {
                return row.is_superuser === true ? t("accounts.operator") : t("accounts.noPerson");
              }
              const search = new URLSearchParams({ search: display(person.email) });
              return (
                <Link to={`/institution/people?${search.toString()}`}>
                  {display(person.full_name)}
                </Link>
              );
            },
          },
          {
            key: "status",
            label: t("columns.state"),
            render: (row) => (
              <AccountStatusTag status={isAccountStatus(row.status) ? row.status : null} />
            ),
          },
          {
            key: "identities",
            label: t("columns.identities"),
            render: (row) =>
              identitiesOf(row)
                .filter((i) => i.status === "active")
                .map((i) => display(i.provider))
                .join(", ") || "—",
          },
          {
            key: "last_login",
            label: t("columns.lastLogin"),
            render: (row) => (row.last_login ? format.dateTime(display(row.last_login)) : "—"),
          },
        ]}
        rowActions={actions.length > 0 ? actions : undefined}
      />
    </>
  );
}

/** Header shared by the administration sections: Administration › <section>. */
function AdministrationHeader({ section }: { section: string }) {
  const { t } = useTranslation("administration");
  return (
    <PageHeader
      title={t("title")}
      breadcrumbs={[{ label: t("title"), to: "/administration" }, { label: section }]}
    />
  );
}

export function ModulesPage() {
  const { t } = useTranslation("administration");
  return (
    <>
      <AdministrationHeader section={t("sections.modules")} />
      <ModulesPanel />
    </>
  );
}

export function UsersPage() {
  const { t } = useTranslation("administration");
  return (
    <>
      <AdministrationHeader section={t("sections.users")} />
      <UsersPanel />
    </>
  );
}

export function RolesPage() {
  const { t } = useTranslation("administration");
  return (
    <>
      <AdministrationHeader section={t("sections.roles")} />
      <ResourceList
        title={t("sections.roles")}
        endpoint="/api/v1/roles/"
        createPermission="access_control.add_role"
        columns={[
          { key: "code", label: t("columns.code") },
          { key: "name", label: t("columns.name") },
          { key: "is_system", label: t("columns.system") },
        ]}
        fields={[
          { name: "code", label: t("columns.code"), type: "text", required: true },
          { name: "name", label: t("columns.name"), type: "text", required: true },
        ]}
      />
    </>
  );
}

export function AuditPage() {
  const { t } = useTranslation("administration");
  const format = useFormatters();
  return (
    <>
      <AdministrationHeader section={t("sections.audit")} />
      <ResourceList
        title={t("sections.audit")}
        endpoint="/api/v1/audit/records/"
        columns={[
          {
            key: "timestamp",
            label: t("columns.when"),
            render: (row) => format.dateTime(display(row.timestamp)),
          },
          { key: "actor_username", label: t("columns.actor") },
          { key: "action", label: t("columns.action") },
          { key: "entity_label", label: t("columns.entity") },
        ]}
      />
    </>
  );
}

/**
 * "/administration" itself: opens the first section (in menu order) the user may see. The
 * sections are separate pages listed under Administration in the side navigation.
 */
export default function AdministrationPage() {
  const { t } = useTranslation();
  const access = useAccess();
  const first = FEATURES.find(
    (feature) =>
      feature.group === "administration" && !feature.hidden && isFeatureAvailable(feature, access),
  );
  if (first) return <Navigate to={`/${first.path}`} replace />;
  return (
    <section className="cm-section" role="alert">
      <h1>{t("access.forbiddenTitle")}</h1>
      <p>{t("access.forbiddenText")}</p>
    </section>
  );
}
