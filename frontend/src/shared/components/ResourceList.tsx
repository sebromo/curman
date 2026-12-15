import { Add } from "@carbon/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
  Button,
  Checkbox,
  ComboBox,
  ComposedModal,
  FilterableMultiSelect,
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
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { ReactNode, SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ConfirmDialog, EmptyState, LoadingState, Notice } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import orderingFields from "@/shared/api/ordering.json";
import { queryClient } from "@/shared/api/query";
import Prerequisites from "@/shared/components/Prerequisites";
import type { Prerequisite, PrerequisiteStatus } from "@/shared/components/Prerequisites";
import { useFormatters } from "@/shared/i18n/format";
import type { Formatters } from "@/shared/i18n/format";

export type Row = Record<string, unknown>;

export interface Column {
  key: string;
  label: string;
  render?: (row: Row) => ReactNode;
  /** Set to false to turn off sorting on a column the API could sort. */
  sortable?: boolean;
}

type SortDirection = "ASC" | "DESC";

const SORTABLE: Record<string, readonly string[] | undefined> = orderingFields;

/** Fields the endpoint's list can be sorted by (generated from the OpenAPI schema). */
export function sortableFields(endpoint: string): readonly string[] {
  return SORTABLE[endpoint.split("?")[0] ?? endpoint] ?? [];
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
    | "relation"
    | "relations";
  required?: boolean;
  options?: FieldOption[];
  /** For "relation" (one record) and "relations" (several records) fields: list endpoint and
   * the property shown as the option label. */
  endpoint?: string;
  optionLabel?: string;
  emptyMessage?: string;
  /** Short guidance shown under the field. */
  helperText?: string;
  /** Relation fields: the related record can be created without leaving this form. */
  create?: RelatedCreate;
  /** Relation fields: where its records are configured, offered when none can be chosen. */
  prerequisite?: RelationPrerequisite;
  /** Shown only while the checkbox field with this name is ticked. */
  showWhen?: string;
  /** Checkbox fields: ticked when creating a record. */
  checkedByDefault?: boolean;
}

/** Creation of a related record from a relation field, through its normal API endpoint. */
export interface RelatedCreate {
  /** Name of the related record, e.g. "Organizational unit". */
  title: string;
  endpoint: string;
  permission: string;
  fields: FieldDef[];
  fixedValues?: Row;
}

export interface RelationPrerequisite {
  /** Name of what is needed, e.g. "Organizational units". */
  label: string;
  /** Screen where it is configured; omit when it is configured on the same screen. */
  to?: string;
  /** Permission needed to open that screen (the link is offered only with it). */
  permission?: string;
  /** Module that owns the screen (the link is offered only while it is enabled). */
  moduleCode?: string;
}

/** What a relation field can offer: loading, usable options, or why there are none. */
type RelationState = "loading" | "ready" | Exclude<PrerequisiteStatus, "complete">;

export interface ActionInput {
  label: string;
  required?: boolean;
  /** Free text (default), long text, a password or a choice among options. */
  type?: "text" | "textarea" | "password" | "select";
  options?: FieldOption[];
  helperText?: string;
}

export interface RowAction {
  label: string;
  /** `input` is the value typed in the confirmation dialog when the action declares one. */
  run: (row: Row, input: string) => Promise<unknown>;
  /** Asks for a value (a reason, notes, a decision) in the confirmation dialog; a function
   * builds it from the row (e.g. options among the row's own items). */
  input?: ActionInput | ((row: Row) => ActionInput);
  visible?: (row: Row) => boolean;
  /**
   * Text of a confirmation dialog shown before running the action. Use it for irreversible or
   * sensitive operations (publish, close, approve, retire…).
   */
  confirm?: (row: Row) => string;
  /** Marks a destructive action (red confirmation button). */
  danger?: boolean;
  /** Asks for several values in a form (like the creation one) instead of a confirmation;
   * `submit` receives them in place of `run`. */
  form?: { fields: FieldDef[]; submit: (row: Row, values: Row) => Promise<unknown> };
}

function inputOf({ action, row }: { action: RowAction; row: Row }): ActionInput | undefined {
  return typeof action.input === "function" ? action.input(row) : action.input;
}

interface Page {
  count: number;
  results: Row[];
}

/** Row editing: a form like the creation one, filled with the row, saved with PATCH. */
export interface EditConfig {
  fields: FieldDef[];
  /** Permission required to offer editing (the backend enforces it regardless). */
  permission?: string;
  visible?: (row: Row) => boolean;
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
  edit?: EditConfig;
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
  /** Receives the record the API returned after a creation. */
  onCreated?: (created: unknown) => void;
  /** Search text the list starts with (e.g. from a link to one record). */
  initialSearch?: string;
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

const toOption = (record: Row, optionLabel: string): FieldOption => ({
  value: display(record.id),
  label: display(record[optionLabel]),
});

/** Pause after the last keystroke before a relation field searches the server. */
const SEARCH_DELAY_MS = 300;

function useDebounced(value: string, delay: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

interface RelationOptions {
  options: FieldOption[];
  /** More records exist than the first page holds: typing then searches the server. */
  truncated: boolean;
  state: RelationState;
  error: string | null;
}

/**
 * Options of a relation field, reloaded when `reloadKey` changes. When nothing can be chosen it
 * says why: none exist, some exist but none is eligible (only for fields that declare where
 * their records are configured, whose endpoint filter is an eligibility rule), the user may not
 * see them, or their module is disabled.
 */
function useRelationOptions(field: FieldDef, reloadKey: number): RelationOptions | null {
  const { t } = useTranslation();
  const { isModuleEnabled } = useAccess();
  const { endpoint, optionLabel = "name", prerequisite } = field;
  const moduleOff =
    prerequisite?.moduleCode !== undefined && !isModuleEnabled(prerequisite.moduleCode);
  const checkEligibility = prerequisite !== undefined;
  const requestKey = `${endpoint ?? ""}|${optionLabel}|${reloadKey}`;
  const [loaded, setLoaded] = useState<(RelationOptions & { key: string }) | null>(null);
  useEffect(() => {
    if (!endpoint) return;
    let cancelled = false;
    const done = (value: RelationOptions) => {
      if (!cancelled) setLoaded({ key: requestKey, ...value });
    };
    apiRequest<Page>(withQuery(endpoint, new URLSearchParams({ limit: "200" })))
      .then(async (page) => {
        const options = page.results.map((r) => toOption(r, optionLabel));
        const truncated = page.count > options.length;
        if (options.length > 0) {
          done({ options, truncated, state: "ready", error: null });
          return;
        }
        const base = endpoint.split("?")[0] ?? endpoint;
        if (!checkEligibility || base === endpoint) {
          done({ options, truncated, state: "missing", error: null });
          return;
        }
        const all = await apiRequest<Page>(withQuery(base, new URLSearchParams({ limit: "1" })));
        done({
          options,
          truncated,
          state: all.count > 0 ? "inactive_only" : "missing",
          error: null,
        });
      })
      .catch((caught: unknown) => {
        if (caught instanceof ApiError && caught.status === 403) {
          done({
            options: [],
            truncated: false,
            state: moduleOff ? "unavailable" : "no_permission",
            error: null,
          });
          return;
        }
        done({
          options: [],
          truncated: false,
          state: "ready",
          error: caught instanceof ApiError ? caught.message : t("errors.generic"),
        });
      });
    return () => {
      cancelled = true;
    };
  }, [endpoint, optionLabel, requestKey, checkEligibility, moduleOff, t]);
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

interface RelationProps {
  reloadKey: number;
  preselect?: string;
  onState: (name: string, state: RelationState) => void;
  /** Present when the user may create the related record from here. */
  onCreate?: () => void;
}

function FieldInput({
  field,
  error,
  idPrefix,
  relation,
  initial,
  onToggle,
}: {
  field: FieldDef;
  error?: string;
  idPrefix: string;
  relation: RelationProps;
  /** Current value when editing a record. */
  initial?: unknown;
  /** Checkbox fields: reports the ticked state (fields may depend on it). */
  onToggle?: (checked: boolean) => void;
}) {
  const id = `${idPrefix}-${field.name}`;
  const value = initial === undefined || initial === null ? undefined : display(initial);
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
      return <TextArea {...common} rows={3} defaultValue={value} />;
    case "checkbox":
      return (
        <Checkbox
          id={id}
          name={field.name}
          labelText={field.label}
          invalid={Boolean(error)}
          invalidText={error}
          helperText={field.helperText}
          defaultChecked={
            initial === undefined ? field.checkedByDefault === true : initial === true
          }
          onChange={(_event, { checked }) => onToggle?.(checked)}
        />
      );
    case "select":
      return (
        <Select {...common} defaultValue={value ?? ""}>
          <SelectItem value="" text="" />
          {field.options?.map((o) => (
            <SelectItem key={o.value} value={o.value} text={o.label} />
          ))}
        </Select>
      );
    case "relation":
      return (
        <RelationSelect
          // Starts over when its options reload (e.g. after creating the related record here).
          key={`${String(relation.reloadKey)}-${relation.preselect ?? value ?? ""}`}
          id={id}
          field={field}
          error={error}
          {...relation}
          preselect={relation.preselect ?? value}
        />
      );
    case "relations":
      return (
        <RelationMultiSelect
          id={id}
          field={field}
          error={error}
          reloadKey={relation.reloadKey}
          initial={Array.isArray(initial) ? initial.map(display) : []}
        />
      );
    default:
      return <TextInput {...common} type={field.type} defaultValue={value} />;
  }
}

/**
 * Several related records chosen from a searchable list (an association, e.g. the content that
 * supports an indicator). The chosen ids travel in hidden inputs with the field's name.
 */
function RelationMultiSelect({
  id,
  field,
  error,
  reloadKey,
  initial,
}: {
  id: string;
  field: FieldDef;
  error?: string;
  reloadKey: number;
  initial: string[];
}) {
  const { t } = useTranslation();
  const current = useRelationOptions(field, reloadKey);
  const [values, setValues] = useState<string[]>(initial);
  const options = current?.options ?? [];
  const empty = current !== null && current.state !== "ready" && options.length === 0;
  return (
    <div className="cm-relation">
      {current === null ? (
        <p className="cm-muted">{t("status.loading")}</p>
      ) : (
        <FilterableMultiSelect<FieldOption>
          id={id}
          titleText={fieldLabel(field)}
          items={options}
          itemToString={(item) => item?.label ?? ""}
          initialSelectedItems={options.filter((o) => values.includes(o.value))}
          onChange={({ selectedItems }) => setValues(selectedItems.map((o) => o.value))}
          selectionFeedback="top-after-reopen"
          translateWithId={(messageId) => t(`table.combo.${messageId}`)}
          clearSelectionText={t("table.multi.clearHint")}
          clearSelectionDescription={t("table.multi.selected")}
          disabled={empty}
          invalid={Boolean(error) || Boolean(current.error)}
          invalidText={error ?? current.error ?? undefined}
          helperText={empty && field.emptyMessage ? field.emptyMessage : field.helperText}
        />
      )}
      {values.map((value) => (
        <input key={value} type="hidden" name={field.name} value={value} />
      ))}
      {/* Marks the field as present so an edit can clear every association. */}
      <input type="hidden" name={`${field.name}__present`} value="1" />
    </div>
  );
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
      type={input.type === "password" ? "password" : "text"}
      autoComplete={input.type === "password" ? "new-password" : undefined}
      value={value}
      helperText={input.helperText}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

/**
 * Relation selector with, when allowed, a "New" action that creates the related record. The user
 * types to filter; when the first page does not hold every record, typing searches the server
 * (`?search=`), so no record is out of reach. Remounted (by key) when its options reload.
 */
function RelationSelect({
  id,
  field,
  error,
  reloadKey,
  preselect,
  onState,
  onCreate,
}: { id: string; field: FieldDef; error?: string } & RelationProps) {
  const { t } = useTranslation();
  const { endpoint = "", optionLabel = "name" } = field;
  const current = useRelationOptions(field, reloadKey);
  const state: RelationState = current?.state ?? "loading";
  useEffect(() => onState(field.name, state), [field.name, state, onState]);
  const empty = state !== "loading" && state !== "ready";

  const [value, setValue] = useState(preselect ?? "");
  const [typed, setTyped] = useState("");
  const term = useDebounced(typed.trim(), SEARCH_DELAY_MS);
  const options = current?.options ?? [];
  const searchServer = current?.truncated === true && term !== "";
  const found = useQuery(
    {
      queryKey: ["relation-search", endpoint, optionLabel, term],
      queryFn: async () =>
        (
          await apiRequest<Page>(
            withQuery(endpoint, new URLSearchParams({ search: term, limit: "200" })),
          )
        ).results.map((r) => toOption(r, optionLabel)),
      enabled: searchServer,
    },
    queryClient,
  );
  // A chosen record beyond the first page (an edited row, a record created from here) is
  // fetched on its own, so it shows and is not cleared on save.
  const base = endpoint.split("?")[0] ?? endpoint;
  const missing = value !== "" && current !== null && !options.some((o) => o.value === value);
  const record = useQuery(
    {
      queryKey: ["relation-record", base, optionLabel, value],
      queryFn: async () => toOption(await apiRequest<Row>(`${base}${value}/`), optionLabel),
      enabled: missing,
    },
    queryClient,
  );

  const items = searchServer && found.data ? found.data : options;
  const selected =
    items.find((o) => o.value === value) ??
    options.find((o) => o.value === value) ??
    (record.data?.value === value ? record.data : null);
  const shown = selected && !items.includes(selected) ? [selected, ...items] : items;

  return (
    <div className="cm-relation">
      <ComboBox<FieldOption>
        id={id}
        titleText={fieldLabel(field)}
        aria-label={field.label}
        items={shown}
        itemToString={(item) => item?.label ?? ""}
        selectedItem={selected}
        onChange={({ selectedItem }) => setValue(selectedItem?.value ?? "")}
        onInputChange={setTyped}
        // Carbon's scrolling modal re-centres a field when it receives focus. A click's focus
        // (on mouse down) would move the field before the mouse comes up, so the click, which
        // opens the list, would be lost. Focus is taken on the click instead.
        onMouseDown={(event) => {
          if (document.activeElement !== event.currentTarget) event.preventDefault();
        }}
        inputProps={{ onClick: (event) => event.currentTarget.focus() }}
        // Server results are already filtered; the first page is filtered here.
        shouldFilterItem={({ item, inputValue }) =>
          searchServer || !inputValue || item.label.toLowerCase().includes(inputValue.toLowerCase())
        }
        required={field.required}
        disabled={current === null}
        invalid={Boolean(error) || Boolean(current?.error) || Boolean(found.error)}
        invalidText={error ?? current?.error ?? found.error?.message}
        helperText={empty && field.emptyMessage ? field.emptyMessage : field.helperText}
        translateWithId={(messageId) => t(`table.combo.${messageId}`)}
      />
      {/* Carries the chosen id into the form's FormData; the visible field holds its label. */}
      <input type="hidden" name={field.name} value={value} />
      {onCreate && field.create && (
        <Button
          kind="ghost"
          size="md"
          renderIcon={Add}
          aria-label={t("table.newRelated", { name: field.create.title })}
          onClick={onCreate}
        >
          {t("table.new")}
        </Button>
      )}
    </div>
  );
}

/**
 * Values of the visible fields. When editing, emptied fields are sent too (as "" or, for
 * numbers and relations, null) so a value can be cleared; when creating they are left out.
 */
function buildPayload(form: FormData, fields: FieldDef[], editing = false): Row {
  const payload: Row = {};
  for (const field of fields) {
    const raw = form.get(field.name);
    const numeric = field.type === "number" || field.type === "relation";
    if (field.type === "relations") {
      const ids = form.getAll(field.name).map(Number);
      if (ids.length > 0 || (editing && form.has(`${field.name}__present`))) {
        payload[field.name] = ids;
      }
    } else if (field.type === "checkbox") {
      payload[field.name] = raw !== null;
    } else if (typeof raw === "string" && raw !== "") {
      payload[field.name] = numeric ? Number(raw) : raw;
    } else if (editing && typeof raw === "string" && field.type !== "password") {
      payload[field.name] = numeric ? null : "";
    }
  }
  return payload;
}

interface FormLevelProps {
  formId: string;
  /** What this form does, e.g. "Create: Organizational units" (heads the prerequisites). */
  action: string;
  fields: FieldDef[];
  hidden: boolean;
  reloads: Record<string, number>;
  chosen: Record<string, string>;
  submit: (payload: Row) => Promise<void>;
  onBusy: (busy: boolean) => void;
  onBlocked: (blocked: boolean) => void;
  onCreate: (field: FieldDef) => void;
  /** Values of the record being edited (edit forms only). */
  initial?: Row;
}

/**
 * One form of the creation dialog. Kept mounted while a related record is being created on top
 * of it, so everything already typed is preserved. If a required relation has nothing to choose
 * and cannot be created from here, the prerequisites are shown instead of the form.
 */
function FormLevel({
  formId,
  action,
  fields,
  hidden,
  reloads,
  chosen,
  submit,
  onBusy,
  onBlocked,
  onCreate,
  initial,
}: FormLevelProps) {
  const { t } = useTranslation();
  const { can, isModuleEnabled } = useAccess();
  const formRef = useRef<HTMLFormElement>(null);
  const [ticked, setTicked] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(
      fields
        .filter((f) => f.type === "checkbox")
        .map((f) => [
          f.name,
          initial === undefined ? f.checkedByDefault === true : initial[f.name] === true,
        ]),
    ),
  );
  const shown = fields.filter((f) => f.showWhen === undefined || ticked[f.showWhen] === true);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [states, setStates] = useState<Record<string, RelationState>>({});
  const onState = useCallback(
    (name: string, state: RelationState) =>
      setStates((current) => (current[name] === state ? current : { ...current, [name]: state })),
    [],
  );

  const creatable = (field: FieldDef) => field.create !== undefined && can(field.create.permission);
  const requiredRelations = fields.filter((f) => f.type === "relation" && f.required);
  const settled = requiredRelations.every((f) => states[f.name] && states[f.name] !== "loading");
  const blocked =
    settled && requiredRelations.some((f) => states[f.name] !== "ready" && !creatable(f));
  useEffect(() => {
    if (!hidden) onBlocked(blocked);
  }, [blocked, hidden, onBlocked]);

  // Focus moves into a form when it is shown (opened, or returned to after creating a record).
  useEffect(() => {
    if (hidden) return;
    const target = formRef.current?.querySelector<HTMLElement>("input, select, textarea");
    target?.focus();
  }, [hidden]);

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    onBusy(true);
    setError(null);
    setFieldErrors({});
    const form = new FormData(event.currentTarget);
    const missing = Object.fromEntries(
      shown
        .filter(
          (f) => f.required && f.type !== "checkbox" && display(form.get(f.name)).trim() === "",
        )
        .map((f) => [f.name, t("table.required")]),
    );
    if (Object.keys(missing).length > 0) {
      setFieldErrors(missing);
      setError(t("table.fieldErrors"));
      onBusy(false);
      return;
    }
    try {
      await submit(buildPayload(form, shown, initial !== undefined));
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
    } finally {
      onBusy(false);
    }
  }

  const items: Prerequisite[] = requiredRelations.map((f) => {
    const state = states[f.name] ?? "loading";
    const target = f.prerequisite;
    const reachable =
      target !== undefined &&
      (target.permission === undefined || can(target.permission)) &&
      (target.moduleCode === undefined || isModuleEnabled(target.moduleCode));
    return {
      key: f.name,
      label: target?.label ?? f.label,
      status: state === "ready" || state === "loading" ? "complete" : state,
      to: reachable ? target.to : undefined,
    };
  });

  return (
    <>
      {blocked && !hidden && <Prerequisites action={action} items={items} />}
      <form
        ref={formRef}
        id={formId}
        className="cm-form"
        hidden={hidden || blocked}
        onSubmit={(event) => void handleSubmit(event)}
        noValidate
      >
        {shown.some((f) => f.required) && <p className="cm-muted">{t("table.requiredLegend")}</p>}
        {error && <Notice>{error}</Notice>}
        {shown.map((field) => (
          <FieldInput
            key={field.name}
            field={field}
            idPrefix={formId}
            error={fieldErrors[field.name]}
            initial={initial?.[field.name]}
            onToggle={
              field.type === "checkbox"
                ? (checked) => setTicked((current) => ({ ...current, [field.name]: checked }))
                : undefined
            }
            relation={{
              reloadKey: reloads[field.name] ?? 0,
              preselect: chosen[field.name],
              onState,
              onCreate: creatable(field) ? () => onCreate(field) : undefined,
            }}
          />
        ))}
      </form>
    </>
  );
}

interface Level {
  id: number;
  title: string;
  fields: FieldDef[];
  /** Absent for the dialog's own form. */
  create?: RelatedCreate;
  /** Level and field that asked for this record. */
  parent?: { level: number; field: string };
}

interface CreateDialogProps {
  title: string;
  fields: FieldDef[];
  onSubmit: (payload: Row) => Promise<void>;
  onClose: () => void;
  /** Editing: the record's current values. */
  initial?: Row;
}

/**
 * Creation form in a modal; server validation messages appear next to their fields. A related
 * record can be created on top of the form (the form stays as it was) and comes back selected.
 */
function CreateDialog({ title, fields, onSubmit, onClose, initial }: CreateDialogProps) {
  const { t } = useTranslation();
  const baseId = useId();
  const nextId = useRef(1);
  const root: Level = { id: 0, title, fields };
  const [levels, setLevels] = useState<Level[]>([root]);
  const [busy, setBusy] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [reloads, setReloads] = useState<Record<number, Record<string, number>>>({});
  const [chosen, setChosen] = useState<Record<number, Record<string, string>>>({});
  const [announcement, setAnnouncement] = useState("");
  const top = levels[levels.length - 1] ?? root;
  const formId = (level: Level) => `${baseId}-form-${String(level.id)}`;

  const back = () => {
    if (levels.length > 1) {
      setBlocked(false);
      setLevels((current) => current.slice(0, -1));
    } else onClose();
  };

  const openCreate = (level: Level, field: FieldDef) => {
    const create = field.create;
    if (!create) return;
    setAnnouncement("");
    setBlocked(false);
    const id = nextId.current++;
    setLevels((current) => [
      ...current,
      {
        id,
        title: `${t("table.create")}: ${create.title}`,
        fields: create.fields,
        create,
        parent: { level: level.id, field: field.name },
      },
    ]);
  };

  async function submitLevel(level: Level, payload: Row) {
    if (!level.create || !level.parent) {
      await onSubmit(payload);
      return;
    }
    const created = await apiRequest<Row>(level.create.endpoint, {
      method: "POST",
      body: { ...payload, ...level.create.fixedValues },
    });
    const { level: parentId, field } = level.parent;
    setChosen((current) => ({
      ...current,
      [parentId]: { ...current[parentId], [field]: display(created.id) },
    }));
    setReloads((current) => ({
      ...current,
      [parentId]: { ...current[parentId], [field]: (current[parentId]?.[field] ?? 0) + 1 },
    }));
    setBlocked(false);
    setLevels((current) => current.filter((l) => l.id !== level.id));
    setAnnouncement(t("table.createdAndSelected", { name: level.create.title }));
  }

  return (
    <ComposedModal open size="md" aria-label={top.title} onClose={back} preventCloseOnClickOutside>
      <ModalHeader
        title={top.title}
        // Where the user returns after creating the related record.
        label={
          levels.length > 1
            ? levels
                .slice(0, -1)
                .map((l) => l.title)
                .join(" › ")
            : undefined
        }
        closeModal={back}
        iconDescription={t("dialog.close")}
      />
      <ModalBody hasForm>
        <p className="cm-visually-hidden" role="status" aria-live="polite">
          {announcement}
        </p>
        {levels.map((level) => (
          <FormLevel
            key={level.id}
            formId={formId(level)}
            action={level.title}
            fields={level.fields}
            hidden={level.id !== top.id}
            reloads={reloads[level.id] ?? {}}
            chosen={chosen[level.id] ?? {}}
            submit={(payload) => submitLevel(level, payload)}
            onBusy={setBusy}
            onBlocked={setBlocked}
            onCreate={(field) => openCreate(level, field)}
            initial={level.id === root.id ? initial : undefined}
          />
        ))}
      </ModalBody>
      <ModalFooter>
        <Button kind="secondary" type="button" onClick={back}>
          {levels.length > 1 ? t("table.back") : t("table.cancel")}
        </Button>
        {!blocked && (
          <Button kind="primary" type="submit" form={formId(top)} disabled={busy}>
            {busy ? t("table.saving") : t("table.save")}
          </Button>
        )}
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
  edit,
  pageSize: initialPageSize = 10,
  refreshKey = 0,
  fixedValues,
  description,
  onChanged,
  onCreated,
  initialSearch = "",
}: Props) {
  const { t } = useTranslation();
  const { can } = useAccess();
  const format = useFormatters();
  const headingId = useId();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(initialPageSize);
  const [search, setSearch] = useState(initialSearch);
  const [sort, setSort] = useState<{ key: string; direction: SortDirection } | null>(null);
  const [reloads, setReloads] = useState(0);
  const [loaded, setLoaded] = useState<{
    key: string;
    rows: Row[];
    count: number;
    error: string | null;
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<Row | null>(null);
  const [pending, setPending] = useState<{ action: RowAction; row: Row } | null>(null);
  const [formAction, setFormAction] = useState<{ action: RowAction; row: Row } | null>(null);
  const [actionInput, setActionInput] = useState("");
  const [running, setRunning] = useState(false);

  const offset = (page - 1) * pageSize;
  const ordering = sort ? `${sort.direction === "DESC" ? "-" : ""}${sort.key}` : "";
  const requestKey = `${endpoint}|${pageSize}|${offset}|${search}|${ordering}|${reloads}|${refreshKey}`;
  useEffect(() => {
    let cancelled = false;
    const params = new URLSearchParams({ limit: String(pageSize), offset: String(offset) });
    if (search) params.set("search", search);
    if (ordering) params.set("ordering", ordering);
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
  }, [endpoint, offset, search, ordering, pageSize, requestKey, t]);

  const sortable = new Set(sortableFields(endpoint));
  const isSortable = (column: Column) => column.sortable !== false && sortable.has(column.key);
  // Carbon's cycle: none → ascending → descending → none.
  function toggleSort(key: string) {
    setPage(1);
    setSort((current) => {
      if (current?.key !== key) return { key, direction: "ASC" };
      return current.direction === "ASC" ? { key, direction: "DESC" } : null;
    });
  }

  const rows = loaded?.rows ?? [];
  const count = loaded?.count ?? 0;
  const loadError = loaded?.error ?? null;
  // A refused action keeps the list on screen: the user needs it to see why and to retry.
  const state = loadError ? "error" : loaded?.key === requestKey ? "ready" : "loading";

  const reload = useCallback(() => setReloads((n) => n + 1), []);

  async function create(payload: Row) {
    const created = await apiRequest(endpoint.split("?")[0] ?? endpoint, {
      method: "POST",
      body: { ...payload, ...fixedValues },
    });
    setShowForm(false);
    onCreated?.(created);
    reload();
    onChanged?.();
  }

  async function save(row: Row, payload: Row) {
    const base = endpoint.split("?")[0] ?? endpoint;
    await apiRequest(`${base}${display(row.id)}/`, { method: "PATCH", body: payload });
    setEditing(null);
    reload();
    onChanged?.();
  }

  async function submitForm(action: RowAction, row: Row, values: Row) {
    await action.form?.submit(row, values);
    setFormAction(null);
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

  const pendingInput = pending ? inputOf(pending) : undefined;
  const canCreate = fields !== undefined && (!createPermission || can(createPermission));
  const canEdit = edit !== undefined && (!edit.permission || can(edit.permission));
  const editable = (row: Row) => edit !== undefined && canEdit && (edit.visible?.(row) ?? true);
  const visibleActions = (row: Row) => rowActions?.filter((a) => a.visible?.(row) ?? true) ?? [];
  const hasActions = rowActions !== undefined || canEdit;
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

      {canEdit && editing && (
        <CreateDialog
          title={`${t("table.edit")}: ${title}`}
          fields={edit.fields}
          initial={editing}
          onSubmit={(payload) => save(editing, payload)}
          onClose={() => setEditing(null)}
        />
      )}

      {formAction?.action.form && (
        <CreateDialog
          title={formAction.action.label}
          fields={formAction.action.form.fields}
          onSubmit={(values) => submitForm(formAction.action, formAction.row, values)}
          onClose={() => setFormAction(null)}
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
                {columns.map((c) =>
                  isSortable(c) ? (
                    <TableHeader
                      key={c.key}
                      scope="col"
                      isSortable
                      isSortHeader={sort?.key === c.key}
                      sortDirection={sort?.key === c.key ? sort.direction : "NONE"}
                      onClick={() => toggleSort(c.key)}
                    >
                      {c.label}
                    </TableHeader>
                  ) : (
                    <TableHeader key={c.key} scope="col">
                      {c.label}
                    </TableHeader>
                  ),
                )}
                {hasActions && <TableHeader scope="col">{t("table.actions")}</TableHeader>}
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
                  {hasActions && (
                    <TableCell>
                      <div className="cm-table-actions">
                        {editable(row) && (
                          <Button
                            kind="ghost"
                            size="sm"
                            disabled={running}
                            onClick={() => setEditing(row)}
                          >
                            {t("table.edit")}
                          </Button>
                        )}
                        {visibleActions(row).map((action) => (
                          <Button
                            key={action.label}
                            kind={action.danger ? "danger--ghost" : "ghost"}
                            size="sm"
                            disabled={running}
                            onClick={() => {
                              if (action.form) setFormAction({ action, row });
                              else if (action.confirm || action.input) {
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
            if (inputOf(pending)?.required && actionInput.trim() === "") return;
            void runAction(pending.action, pending.row, actionInput);
          }}
          onCancel={() => setPending(null)}
        >
          {pending.action.confirm && <p>{pending.action.confirm(pending.row)}</p>}
          {pendingInput && (
            <ActionInputField input={pendingInput} value={actionInput} onChange={setActionInput} />
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}
