import { Add } from "@carbon/icons-react";
import {
  Button,
  Checkbox,
  ComposedModal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Pagination,
  Search,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TextArea,
  TextInput,
} from "@carbon/react";
import { useCallback, useEffect, useId, useState } from "react";
import type { ReactNode, SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ConfirmDialog, EmptyState, LoadingState, Notice } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";
import type { Formatters } from "@/shared/i18n/format";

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
    | "datetime-local"
    | "checkbox"
    | "select"
    | "relation";
  required?: boolean;
  options?: FieldOption[];
  /** For "relation" fields: list endpoint and the property shown as the option label. */
  endpoint?: string;
  optionLabel?: string;
  emptyMessage?: string;
  /** Short guidance shown under the field. */
  helperText?: string;
}

export interface ActionInput {
  label: string;
  required?: boolean;
  /** Free text (default), long text or a choice among options. */
  type?: "text" | "textarea" | "select";
  options?: FieldOption[];
  helperText?: string;
}

export interface RowAction {
  label: string;
  /** `input` is the value typed in the confirmation dialog when the action declares one. */
  run: (row: Row, input: string) => Promise<unknown>;
  /** Asks for a value (a reason, notes, a decision) in the confirmation dialog. */
  input?: ActionInput;
  visible?: (row: Row) => boolean;
  /**
   * Text of a confirmation dialog shown before running the action. Use it for irreversible or
   * sensitive operations (publish, close, approve, retire…).
   */
  confirm?: (row: Row) => string;
  /** Marks a destructive action (red confirmation button). */
  danger?: boolean;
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
  /** Optional text under the section title. */
  description?: ReactNode;
  /** Called after this list creates a record or runs a row action, so a parent can refresh
   * data it derives from the same records. */
  onChanged?: () => void;
}

export function display(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISO_DATE_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

/** Default cell rendering: localized booleans and dates, a dash for missing values. */
function formatCell(value: unknown, format: Formatters, yes: string, no: string): string {
  if (typeof value === "boolean") return value ? yes : no;
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string" && ISO_DATE.test(value)) return format.day(value);
  if (typeof value === "string" && ISO_DATE_TIME.test(value)) return format.dateTime(value);
  return display(value);
}

const withQuery = (endpoint: string, params: URLSearchParams) =>
  `${endpoint}${endpoint.includes("?") ? "&" : "?"}${params.toString()}`;

function useRelationOptions(field: FieldDef) {
  const { t } = useTranslation();
  const { endpoint, optionLabel = "name" } = field;
  const requestKey = `${endpoint ?? ""}|${optionLabel}`;
  const [loaded, setLoaded] = useState<{
    key: string;
    options: FieldOption[];
    error: string | null;
  } | null>(null);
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
  return loaded?.key === requestKey ? loaded : null;
}

/** Visible label; required fields get an asterisk (the input itself carries `required`). */
function fieldLabel(field: FieldDef): ReactNode {
  return field.required ? (
    <>
      {field.label}
      <span className="cm-required" aria-hidden="true">
        {" *"}
      </span>
    </>
  ) : (
    field.label
  );
}

function FieldInput({ field, error }: { field: FieldDef; error?: string }) {
  const id = `field-${field.name}`;
  const common = {
    id,
    name: field.name,
    labelText: fieldLabel(field),
    required: field.required,
    invalid: Boolean(error),
    invalidText: error,
    helperText: field.helperText,
    // Carbon links the message only through aria-errormessage; describedby makes screen readers
    // read it with the field (and satisfies axe's aria-valid-attr-value rule).
    "aria-describedby": error ? `${id}-error-msg` : undefined,
  };
  switch (field.type) {
    case "textarea":
      return <TextArea {...common} rows={3} />;
    case "checkbox":
      return (
        <Checkbox
          id={id}
          name={field.name}
          labelText={field.label}
          invalid={Boolean(error)}
          invalidText={error}
        />
      );
    case "select":
      return (
        <Select {...common} defaultValue="">
          <SelectItem value="" text="" />
          {field.options?.map((o) => (
            <SelectItem key={o.value} value={o.value} text={o.label} />
          ))}
        </Select>
      );
    case "relation":
      return <RelationSelect field={field} error={error} />;
    default:
      return <TextInput {...common} type={field.type} />;
  }
}

function ActionInputField({
  input,
  value,
  onChange,
}: {
  input: ActionInput;
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const labelText = input.required ? `${input.label} *` : input.label;
  if (input.type === "select") {
    return (
      <Select
        id={id}
        labelText={labelText}
        value={value}
        helperText={input.helperText}
        onChange={(event) => onChange(event.target.value)}
      >
        <SelectItem value="" text="" />
        {input.options?.map((o) => (
          <SelectItem key={o.value} value={o.value} text={o.label} />
        ))}
      </Select>
    );
  }
  if (input.type === "textarea") {
    return (
      <TextArea
        id={id}
        labelText={labelText}
        rows={4}
        value={value}
        helperText={input.helperText}
        onChange={(event) => onChange(event.target.value)}
      />
    );
  }
  return (
    <TextInput
      id={id}
      labelText={labelText}
      value={value}
      helperText={input.helperText}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

function RelationSelect({ field, error }: { field: FieldDef; error?: string }) {
  const current = useRelationOptions(field);
  const empty = current !== null && !current.error && current.options.length === 0;
  return (
    <Select
      id={`field-${field.name}`}
      name={field.name}
      labelText={fieldLabel(field)}
      required={field.required}
      defaultValue=""
      invalid={Boolean(error) || Boolean(current?.error)}
      invalidText={error ?? current?.error ?? undefined}
      helperText={empty ? field.emptyMessage : field.helperText}
    >
      <SelectItem value="" text="" />
      {current?.options.map((o) => (
        <SelectItem key={o.value} value={o.value} text={o.label} />
      ))}
    </Select>
  );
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

interface CreateDialogProps {
  title: string;
  fields: FieldDef[];
  onSubmit: (payload: Row) => Promise<void>;
  onClose: () => void;
}

/** Creation form in a modal; server validation messages appear next to their fields. */
function CreateDialog({ title, fields, onSubmit, onClose }: CreateDialogProps) {
  const { t } = useTranslation();
  const formId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setFieldErrors({});
    const form = new FormData(event.currentTarget);
    const missing = Object.fromEntries(
      fields
        .filter(
          (f) => f.required && f.type !== "checkbox" && display(form.get(f.name)).trim() === "",
        )
        .map((f) => [f.name, t("table.required")]),
    );
    if (Object.keys(missing).length > 0) {
      setFieldErrors(missing);
      setError(t("table.fieldErrors"));
      setBusy(false);
      return;
    }
    try {
      await onSubmit(buildPayload(form, fields));
    } catch (caught) {
      if (caught instanceof ApiError) {
        const known = Object.fromEntries(
          Object.entries(caught.fields).filter(([name]) => fields.some((f) => f.name === name)),
        );
        // Field messages are shown (and announced) next to their fields; the summary only
        // repeats messages that do not belong to a visible field.
        const onlyFieldErrors =
          Object.keys(known).length > 0 &&
          Object.keys(known).length === Object.keys(caught.fields).length;
        setError(onlyFieldErrors ? t("table.fieldErrors") : caught.message);
        setFieldErrors(known);
      } else {
        setError(t("errors.generic"));
      }
      setBusy(false);
    }
  }

  return (
    <ComposedModal open size="md" aria-label={title} onClose={onClose} preventCloseOnClickOutside>
      <ModalHeader title={title} closeModal={onClose} iconDescription={t("dialog.close")} />
      <ModalBody hasForm>
        <form id={formId} className="cm-form" onSubmit={(event) => void submit(event)} noValidate>
          {fields.some((f) => f.required) && (
            <p className="cm-muted">{t("table.requiredLegend")}</p>
          )}
          {error && <Notice>{error}</Notice>}
          {fields.map((field) => (
            <FieldInput key={field.name} field={field} error={fieldErrors[field.name]} />
          ))}
        </form>
      </ModalBody>
      <ModalFooter>
        <Button kind="secondary" type="button" onClick={onClose}>
          {t("table.cancel")}
        </Button>
        <Button kind="primary" type="submit" form={formId} disabled={busy}>
          {busy ? t("table.saving") : t("table.save")}
        </Button>
      </ModalFooter>
    </ComposedModal>
  );
}

/**
 * Standard listing pattern: titled section, search, server-side pagination, row actions (with
 * optional confirmation) and a creation dialog. Loading, empty and error states are built in.
 */
export default function ResourceList({
  title,
  endpoint,
  columns,
  fields,
  createPermission,
  searchable = true,
  rowActions,
  pageSize: initialPageSize = 10,
  refreshKey = 0,
  fixedValues,
  description,
  onChanged,
}: Props) {
  const { t } = useTranslation();
  const { can } = useAccess();
  const format = useFormatters();
  const headingId = useId();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);
  const [search, setSearch] = useState("");
  const [reloads, setReloads] = useState(0);
  const [loaded, setLoaded] = useState<{
    key: string;
    rows: Row[];
    count: number;
    error: string | null;
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [pending, setPending] = useState<{ action: RowAction; row: Row } | null>(null);
  const [actionInput, setActionInput] = useState("");
  const [running, setRunning] = useState(false);

  const offset = (page - 1) * pageSize;
  const requestKey = `${endpoint}|${pageSize}|${offset}|${search}|${reloads}|${refreshKey}`;
  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({ limit: String(pageSize), offset: String(offset) });
    if (search) params.set("search", search);
    apiRequest<Page>(withQuery(endpoint, params))
      .then((result) => {
        if (!cancelled) {
          setLoaded({ key: requestKey, rows: result.results, count: result.count, error: null });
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
  const loadError = loaded?.error ?? null;
  // A refused action keeps the list on screen: the user needs it to see why and to retry.
  const state = loadError ? "error" : loaded?.key === requestKey ? "ready" : "loading";

  const reload = useCallback(() => setReloads((n) => n + 1), []);

  async function create(payload: Row) {
    await apiRequest(endpoint.split("?")[0] ?? endpoint, {
      method: "POST",
      body: { ...payload, ...fixedValues },
    });
    setShowForm(false);
    reload();
    onChanged?.();
  }

  async function runAction(action: RowAction, row: Row, input = "") {
    setActionError(null);
    setRunning(true);
    try {
      await action.run(row, input);
      reload();
      onChanged?.();
    } catch (error) {
      setActionError(error instanceof ApiError ? error.message : t("errors.generic"));
    } finally {
      setRunning(false);
      setPending(null);
    }
  }

  const canCreate = fields !== undefined && (!createPermission || can(createPermission));
  const visibleActions = (row: Row) => rowActions?.filter((a) => a.visible?.(row) ?? true) ?? [];
  const pageSizes = [...new Set([initialPageSize, 10, 25, 50, 100])].sort((a, b) => a - b);

  return (
    <section className="cm-section" aria-labelledby={headingId}>
      <div className="cm-section__header">
        <h2 id={headingId}>{title}</h2>
        {canCreate && (
          <Button size="md" renderIcon={Add} onClick={() => setShowForm(true)}>
            {t("table.create")}
          </Button>
        )}
      </div>
      {description && <p className="cm-section__description">{description}</p>}

      {canCreate && showForm && (
        <CreateDialog
          title={`${t("table.create")}: ${title}`}
          fields={fields}
          onSubmit={create}
          onClose={() => setShowForm(false)}
        />
      )}

      {searchable && (
        <Search
          size="md"
          labelText={t("table.search")}
          placeholder={t("table.search")}
          closeButtonLabelText={t("dialog.close")}
          value={search}
          onChange={(event) => {
            setPage(1);
            setSearch(event.target.value);
          }}
        />
      )}

      {actionError && <Notice>{actionError}</Notice>}
      {state === "loading" && <LoadingState />}
      {state === "error" && loadError && <Notice>{loadError}</Notice>}
      {state === "ready" && rows.length === 0 && <EmptyState title={t("table.empty")} />}
      {state === "ready" && rows.length > 0 && (
        <TableContainer>
          <Table size="md" useZebraStyles={false} aria-labelledby={headingId}>
            <TableHead>
              <TableRow>
                {columns.map((c) => (
                  <TableHeader key={c.key} scope="col">
                    {c.label}
                  </TableHeader>
                ))}
                {rowActions && <TableHeader scope="col">{t("table.actions")}</TableHeader>}
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((row, index) => (
                <TableRow key={display(row.id) || index}>
                  {columns.map((c) => (
                    <TableCell key={c.key}>
                      {c.render
                        ? c.render(row)
                        : formatCell(row[c.key], format, t("table.yes"), t("table.no"))}
                    </TableCell>
                  ))}
                  {rowActions && (
                    <TableCell>
                      <div className="cm-table-actions">
                        {visibleActions(row).map((action) => (
                          <Button
                            key={action.label}
                            kind={action.danger ? "danger--ghost" : "ghost"}
                            size="sm"
                            disabled={running}
                            onClick={() => {
                              if (action.confirm || action.input) {
                                setActionInput("");
                                setPending({ action, row });
                              } else void runAction(action, row);
                            }}
                          >
                            {action.label}
                          </Button>
                        ))}
                      </div>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <p className="cm-muted">{t("table.count", { count })}</p>
      {count > (pageSizes[0] ?? initialPageSize) && (
        <Pagination
          page={page}
          pageSize={pageSize}
          pageSizes={pageSizes}
          totalItems={count}
          backwardText={t("table.previous")}
          forwardText={t("table.next")}
          itemsPerPageText={t("table.itemsPerPage")}
          pageNumberText={t("table.pageNumber")}
          itemRangeText={(min, max, total) => t("table.itemRange", { min, max, total })}
          pageRangeText={(_current, total) => t("table.pageRange", { total })}
          onChange={({ page: next, pageSize: size }) => {
            setPage(next);
            setPageSize(size);
          }}
        />
      )}

      {pending && (
        <ConfirmDialog
          open
          title={t("table.confirmTitle")}
          confirmLabel={pending.action.label}
          danger={pending.action.danger}
          busy={running}
          onConfirm={() => {
            if (pending.action.input?.required && actionInput.trim() === "") return;
            void runAction(pending.action, pending.row, actionInput);
          }}
          onCancel={() => setPending(null)}
        >
          {pending.action.confirm && <p>{pending.action.confirm(pending.row)}</p>}
          {pending.action.input && (
            <ActionInputField
              input={pending.action.input}
              value={actionInput}
              onChange={setActionInput}
            />
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}
