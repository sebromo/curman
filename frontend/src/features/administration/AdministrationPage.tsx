import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import type { ModuleInfo } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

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

export default function AdministrationPage() {
  const { t } = useTranslation("administration");
  const { can } = useAccess();
  const format = useFormatters();

  return (
    <>
      <h1>{t("title")}</h1>
      <ModulesPanel />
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
