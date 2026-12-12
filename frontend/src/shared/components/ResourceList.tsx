import { useCallback, useEffect, useState } from "react";
import type { ReactNode, SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";

export type Row = Record<string, unknown>;

export interface Column {
  key: string;
  label: string;
  render?: (row: Row) => ReactNode;
}

export interface FieldOption {
  value: string;
  label: string;
}

export interface FieldDef {
  name: string;
  label: string;
  type:
    | "text"
    | "email"
    | "password"
    | "textarea"
    | "number"
    | "date"
    | "checkbox"
    | "select"
    | "relation";
  required?: boolean;
  options?: FieldOption[];
  /** For "relation" fields: list endpoint and the property shown as the option label. */
  endpoint?: string;
  optionLabel?: string;
  emptyMessage?: string;
}

export interface RowAction {
  label: string;
  run: (row: Row) => Promise<unknown>;
  visible?: (row: Row) => boolean;
}

interface Page {
  count: number;
  results: Row[];
}

interface Props {
  title: string;
  endpoint: string;
  columns: Column[];
  fields?: FieldDef[];
  /** Permission required to show the create form (the backend enforces it regardless). */
  createPermission?: string;
  searchable?: boolean;
  rowActions?: RowAction[];
  pageSize?: number;
  /** Increment to force a reload after changes made elsewhere. */
  refreshKey?: number;
  /** Values always added to the create payload (e.g. the parent record's id). */
  fixedValues?: Row;
}

export function display(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

const withQuery = (endpoint: string, params: URLSearchParams) =>
  `${endpoint}${endpoint.includes("?") ? "&" : "?"}${params.toString()}`;

function RelationSelect({ field, id }: { field: FieldDef; id: string }) {
  const [loaded, setLoaded] = useState<{
    key: string;
    options: FieldOption[];
    error: string | null;
  } | null>(null);
  const { endpoint, optionLabel = "name" } = field;
  const { t } = useTranslation();
  const requestKey = `${endpoint ?? ""}|${optionLabel}`;
  useEffect(() => {
    if (!endpoint) return;
    let cancelled = false;
    apiRequest<Page>(withQuery(endpoint, new URLSearchParams({ limit: "200" })))
      .then((page) => {
        if (!cancelled) {
          setLoaded({
            key: requestKey,
            options: page.results.map((r) => ({
              value: display(r.id),
              label: display(r[optionLabel]),
            })),
            error: null,
          });
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setLoaded({
            key: requestKey,
            options: [],
            error: caught instanceof ApiError ? caught.message : t("errors.generic"),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [endpoint, optionLabel, requestKey, t]);
  const current = loaded?.key === requestKey ? loaded : null;
  return (
    <>
      <select id={id} name={field.name} required={field.required} defaultValue="">
        <option value="" />
        {current?.options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      {current?.error && (
        <p className="error" role="alert">
          {current.error}
        </p>
      )}
      {current && !current.error && current.options.length === 0 && field.emptyMessage && (
        <p className="muted">{field.emptyMessage}</p>
      )}
    </>
  );
}

function FieldInput({ field }: { field: FieldDef }) {
  const id = `field-${field.name}`;
  switch (field.type) {
    case "textarea":
      return <textarea id={id} name={field.name} required={field.required} />;
    case "checkbox":
      return <input id={id} name={field.name} type="checkbox" />;
    case "select":
      return (
        <select id={id} name={field.name} required={field.required} defaultValue="">
          <option value="" />
          {field.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      );
    case "relation":
      return <RelationSelect field={field} id={id} />;
    default:
      return <input id={id} name={field.name} type={field.type} required={field.required} />;
  }
}

function buildPayload(form: FormData, fields: FieldDef[]): Row {
  const payload: Row = {};
  for (const field of fields) {
    const raw = form.get(field.name);
    if (field.type === "checkbox") {
      payload[field.name] = raw !== null;
    } else if (typeof raw === "string" && raw !== "") {
      payload[field.name] =
        field.type === "number" || field.type === "relation" ? Number(raw) : raw;
    }
  }
  return payload;
}

export default function ResourceList({
  title,
  endpoint,
  columns,
  fields,
  createPermission,
  searchable = true,
  rowActions,
  pageSize = 10,
  refreshKey = 0,
  fixedValues,
}: Props) {
  const { t } = useTranslation();
  const { can } = useAccess();
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [reloads, setReloads] = useState(0);
  const [loaded, setLoaded] = useState<{
    key: string;
    rows: Row[];
    count: number;
    error: string | null;
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  const requestKey = `${endpoint}|${pageSize}|${offset}|${search}|${reloads}|${refreshKey}`;
  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({ limit: String(pageSize), offset: String(offset) });
    if (search) params.set("search", search);
    apiRequest<Page>(withQuery(endpoint, params))
      .then((page) => {
        if (!cancelled) {
          setLoaded({ key: requestKey, rows: page.results, count: page.count, error: null });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          const message = error instanceof ApiError ? error.message : t("errors.generic");
          setLoaded({ key: requestKey, rows: [], count: 0, error: message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [endpoint, offset, search, pageSize, requestKey, t]);

  const rows = loaded?.rows ?? [];
  const count = loaded?.count ?? 0;
  const errorText = actionError ?? loaded?.error ?? null;
  const state =
    actionError || loaded?.error ? "error" : loaded?.key === requestKey ? "ready" : "loading";

  const reload = useCallback(() => setReloads((n) => n + 1), []);

  async function handleCreate(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!fields) return;
    setFormError(null);
    try {
      await apiRequest(endpoint.split("?")[0] ?? endpoint, {
        method: "POST",
        body: { ...buildPayload(new FormData(event.currentTarget), fields), ...fixedValues },
      });
      setShowForm(false);
      reload();
    } catch (error) {
      setFormError(error instanceof ApiError ? error.message : t("errors.generic"));
    }
  }

  async function runAction(action: RowAction, row: Row) {
    setActionError(null);
    try {
      await action.run(row);
      reload();
    } catch (error) {
      setActionError(error instanceof ApiError ? error.message : t("errors.generic"));
    }
  }

  const canCreate = fields !== undefined && (!createPermission || can(createPermission));
  const visibleActions = (row: Row) => rowActions?.filter((a) => a.visible?.(row) ?? true) ?? [];
  const slug = title.toLowerCase().replace(/\W+/g, "-");

  return (
    <section className="card" aria-labelledby={`${slug}-title`}>
      <div className="card-header">
        <h2 id={`${slug}-title`}>{title}</h2>
        {canCreate && (
          <button type="button" onClick={() => setShowForm((v) => !v)}>
            {t("table.create")}
          </button>
        )}
      </div>

      {canCreate && showForm && (
        <form className="inline-form" onSubmit={(event) => void handleCreate(event)}>
          {fields.map((field) => (
            <div className="field" key={field.name}>
              <label htmlFor={`field-${field.name}`}>{field.label}</label>
              <FieldInput field={field} />
            </div>
          ))}
          {formError && (
            <p className="error" role="alert">
              {formError}
            </p>
          )}
          <div className="form-actions">
            <button type="submit">{t("table.save")}</button>
            <button type="button" onClick={() => setShowForm(false)}>
              {t("table.cancel")}
            </button>
          </div>
        </form>
      )}

      {searchable && (
        <input
          type="search"
          aria-label={t("table.search")}
          placeholder={t("table.search")}
          value={search}
          onChange={(event) => {
            setOffset(0);
            setSearch(event.target.value);
          }}
        />
      )}

      {state === "loading" && <p role="status">{t("status.loading")}</p>}
      {state === "error" && (
        <p className="error" role="alert">
          {errorText}
        </p>
      )}
      {state === "ready" && rows.length === 0 && <p>{t("table.empty")}</p>}
      {state === "ready" && rows.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c.key} scope="col">
                    {c.label}
                  </th>
                ))}
                {rowActions && <th scope="col">{t("table.actions")}</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={display(row.id) || index}>
                  {columns.map((c) => (
                    <td key={c.key}>
                      {c.render
                        ? c.render(row)
                        : typeof row[c.key] === "boolean"
                          ? t(row[c.key] === true ? "table.yes" : "table.no")
                          : display(row[c.key])}
                    </td>
                  ))}
                  {rowActions && (
                    <td>
                      {visibleActions(row).map((action) => (
                        <button
                          key={action.label}
                          type="button"
                          onClick={() => void runAction(action, row)}
                        >
                          {action.label}
                        </button>
                      ))}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <nav className="pager" aria-label={title}>
        <span>{t("table.count", { count })}</span>
        <button
          type="button"
          disabled={offset === 0}
          onClick={() => setOffset(Math.max(0, offset - pageSize))}
        >
          {t("table.previous")}
        </button>
        <button
          type="button"
          disabled={offset + pageSize >= count}
          onClick={() => setOffset(offset + pageSize)}
        >
          {t("table.next")}
        </button>
      </nav>
    </section>
  );
}
