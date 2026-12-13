import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import type { ModuleInfo } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { InstitutionProfileForm, PeriodsPanel } from "./InstitutionPanel";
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
    <section className="card" aria-labelledby="modules-title">
      <h2 id="modules-title">{t("sections.modules")}</h2>
      <p>{t("modulesHelp")}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th scope="col">{t("columns.module")}</th>
            <th scope="col">{t("columns.requires")}</th>
            <th scope="col">{t("columns.state")}</th>
            <th scope="col">{t("columns.actions")}</th>
          </tr>
        </thead>
        <tbody>
          {modules.map((m) => (
            <tr key={m.code}>
              <td>{i18n.language.startsWith("en") ? m.name_en : m.name}</td>
              <td>{m.requires.join(", ")}</td>
              <td>
                {m.foundational
                  ? t("state.foundational")
                  : m.enabled
                    ? t("state.enabled")
                    : t("state.disabled")}
              </td>
              <td>
                {canChange && !m.foundational && (
                  <button type="button" onClick={() => void toggle(m)}>
                    {m.enabled ? t("actions.disable") : t("actions.enable")}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function UsersPanel() {
  const { t } = useTranslation("administration");
  const { can } = useAccess();
  const [refreshKey, setRefreshKey] = useState(0);
  const canChange = can("identity.change_user");
  const toggle = (row: Row, action: "activate" | "deactivate") =>
    apiRequest(`/api/v1/users/${display(row.id)}/${action}/`, { method: "POST" }).then(() => {
      setRefreshKey((k) => k + 1);
    });

  return (
    <ResourceList
      title={t("sections.users")}
      endpoint="/api/v1/users/"
      createPermission="identity.add_user"
      refreshKey={refreshKey}
      columns={[
        { key: "username", label: t("columns.username") },
        {
          key: "first_name",
          label: t("columns.name"),
          render: (row) => `${display(row.first_name)} ${display(row.last_name)}`.trim(),
        },
        { key: "email", label: t("columns.email") },
        {
          key: "is_active",
          label: t("columns.state"),
          render: (row) => (row.is_active ? t("state.enabled") : t("state.disabled")),
        },
      ]}
      fields={[
        { name: "username", label: t("columns.username"), type: "text", required: true },
        { name: "first_name", label: t("columns.firstName"), type: "text" },
        { name: "last_name", label: t("columns.lastName"), type: "text" },
        { name: "email", label: t("columns.email"), type: "email" },
        { name: "password", label: t("columns.initialPassword"), type: "password" },
      ]}
      rowActions={
        canChange
          ? [
              {
                label: t("actions.deactivate"),
                visible: (row) => row.is_active === true,
                run: (row) => toggle(row, "deactivate"),
              },
              {
                label: t("actions.activate"),
                visible: (row) => row.is_active !== true,
                run: (row) => toggle(row, "activate"),
              },
            ]
          : undefined
      }
    />
  );
}

export default function AdministrationPage() {
  const { t } = useTranslation("administration");
  const { can } = useAccess();
  const format = useFormatters();

  return (
    <>
      <PageHeader title={t("title")} />
      <ModulesPanel />
      {can("organization.change_institutionprofile") && <InstitutionProfileForm />}
      {can("organization.view_academicperiod") && <PeriodsPanel />}
      {can("identity.view_user") && <UsersPanel />}
      {can("access_control.view_role") && (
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
      )}
      {can("audit.view_auditrecord") && (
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
      )}
    </>
  );
}
