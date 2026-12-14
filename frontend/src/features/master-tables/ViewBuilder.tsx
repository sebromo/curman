import { Add, TrashCan } from "@carbon/icons-react";
import {
  Button,
  Checkbox,
  FormGroup,
  NumberInput,
  Select,
  SelectItem,
  TextInput,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { LoadingState, Notice, Section } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";

import ChartsPanel from "./ChartsPanel";
import FeedsPanel from "./FeedsPanel";
import ViewResults from "./ViewResults";
import type { ViewResult } from "./ViewResults";

type TableView = components["schemas"]["TableView"];
type Definition = components["schemas"]["Definition"];
type Spec = components["schemas"]["ViewSpecRequest"];
type Filter = components["schemas"]["ViewFilterRequest"];
type Derived = components["schemas"]["ViewDerivedRequest"];
type Aggregate = components["schemas"]["ViewAggregateRequest"];
type FilterOp = Filter["op"];
type DerivedOp = Derived["op"];
type AggregateFn = Aggregate["fn"];
type Status = components["schemas"]["ViewTableStatusEnum"];

const STATUSES: Status[] = ["approved", "submitted", "draft"];
const FILTER_OPS: FilterOp[] = [
  "eq",
  "ne",
  "lt",
  "lte",
  "gt",
  "gte",
  "contains",
  "in",
  "empty",
  "not_empty",
];
const DERIVED_OPS: DerivedOp[] = ["add", "sub", "mul", "div", "pct", "concat", "year", "month"];
const ONE_ARG: DerivedOp[] = ["year", "month"];
const FNS: AggregateFn[] = ["sum", "avg", "count", "count_distinct", "min", "max"];
const PSEUDO = ["period", "unit", "unit_code"];

interface Option {
  code: string;
  label: string;
}

const isOneOf = <T extends string>(list: readonly T[], value: string): value is T =>
  (list as readonly string[]).includes(value);

/** Filter value as typed by the user; "in" takes a comma-separated list. */
function filterValue(op: FilterOp, text: string): unknown {
  if (op === "in")
    return text
      .split(",")
      .map((v) => v.trim())
      .filter(Boolean);
  return text;
}

function valueText(value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join(", ");
  if (typeof value === "string" || typeof value === "number") return String(value);
  return "";
}

/**
 * Builds a dataset view step by step (which tables, filters, calculated columns, grouping,
 * totals, sorting), runs it in the database to preview the result, and saves it.
 */
export default function ViewBuilder({
  view,
  onSaved,
  canChart = false,
  canFeed = false,
}: {
  view: TableView;
  onSaved: () => void;
  /** Whether the reader may add charts (the backend checks it again). */
  canChart?: boolean;
  /** Whether the reader may feed indicators from the view (the backend checks it again). */
  canFeed?: boolean;
}) {
  const { t } = useTranslation("masterTables");
  const definition = useApiData<Definition>(
    `/api/v1/master-tables/definitions/${String(view.definition)}/`,
    t("errors.load"),
  );
  const [spec, setSpec] = useState<Spec>(view.spec ?? {});
  const [result, setResult] = useState<ViewResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [chartsKey, setChartsKey] = useState(0);

  if (definition.error) return <Notice kind="error">{definition.error}</Notice>;
  if (!definition.data) return <LoadingState />;

  const base: Option[] = [
    ...PSEUDO.map((code) => ({ code, label: t(`views.pseudo.${code}`) })),
    ...definition.data.columns.map((c) => ({ code: c.code, label: c.label })),
  ];
  const derived = spec.derived ?? [];
  const columns: Option[] = [
    ...base,
    ...derived.map((d) => ({ code: d.code, label: d.label ?? d.code })),
  ];
  const filters = spec.filters ?? [];
  const aggregates = spec.aggregates ?? [];
  const groupBy = spec.group_by ?? [];
  const statuses = spec.statuses ?? ["approved"];
  const sort = spec.sort?.[0];
  const outputs: Option[] =
    groupBy.length || aggregates.length
      ? [
          ...columns.filter((c) => groupBy.includes(c.code)),
          ...aggregates.map((a) => ({ code: a.code, label: a.label ?? a.code })),
        ]
      : columns;

  const update = (next: Partial<Spec>) => {
    setSaved(false);
    setSpec({ ...spec, ...next });
  };
  const columnSelect = (
    id: string,
    label: string,
    value: string,
    onChange: (v: string) => void,
    options = columns,
    allowEmpty = false,
  ) => (
    <Select
      id={id}
      size="sm"
      labelText={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {(allowEmpty || !value) && <SelectItem value="" text={allowEmpty ? t("views.none") : ""} />}
      {options.map((c) => (
        <SelectItem key={c.code} value={c.code} text={c.label} />
      ))}
    </Select>
  );

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("views.failed"));
    } finally {
      setBusy(false);
    }
  }

  const preview = () =>
    run(async () => {
      setResult(
        await apiRequest<ViewResult>("/api/v1/master-tables/views/preview/", {
          method: "POST",
          body: { definition: view.definition, spec },
        }),
      );
    });

  const save = () =>
    run(async () => {
      await apiRequest(`/api/v1/master-tables/views/${String(view.id)}/`, {
        method: "PATCH",
        body: { spec },
      });
      setSaved(true);
      setChartsKey((n) => n + 1);
      onSaved();
    });

  return (
    <Section
      title={t("views.builderTitle", { name: view.name })}
      description={t("views.builderHelp")}
      level={2}
    >
      <FormGroup legendText={t("views.statuses")}>
        {STATUSES.map((s) => (
          <Checkbox
            key={s}
            id={`status-${s}`}
            labelText={t(`enums.snapshot.${s}`)}
            checked={statuses.includes(s)}
            onChange={(_event, { checked }) =>
              update({
                statuses: checked ? [...statuses, s] : statuses.filter((v) => v !== s),
              })
            }
          />
        ))}
      </FormGroup>

      <FormGroup legendText={t("views.filters")}>
        {filters.map((f, i) => (
          <div key={`f-${String(i)}`} className="cm-row-actions">
            {columnSelect(`f-col-${String(i)}`, t("views.column"), f.column, (column) =>
              update({ filters: filters.map((x, j) => (j === i ? { ...x, column } : x)) }),
            )}
            <Select
              id={`f-op-${String(i)}`}
              size="sm"
              labelText={t("views.condition")}
              value={f.op}
              onChange={(e) => {
                const op = e.target.value;
                if (isOneOf(FILTER_OPS, op))
                  update({ filters: filters.map((x, j) => (j === i ? { ...x, op } : x)) });
              }}
            >
              {FILTER_OPS.map((op) => (
                <SelectItem key={op} value={op} text={t(`views.ops.${op}`)} />
              ))}
            </Select>
            {f.op !== "empty" && f.op !== "not_empty" && (
              <TextInput
                id={`f-val-${String(i)}`}
                size="sm"
                labelText={t("views.value")}
                helperText={f.op === "in" ? t("views.inHelp") : undefined}
                value={valueText(f.value)}
                onChange={(e) =>
                  update({
                    filters: filters.map((x, j) =>
                      j === i ? { ...x, value: filterValue(f.op, e.target.value) } : x,
                    ),
                  })
                }
              />
            )}
            <Button
              kind="ghost"
              size="sm"
              hasIconOnly
              renderIcon={TrashCan}
              iconDescription={t("views.remove")}
              onClick={() => update({ filters: filters.filter((_x, j) => j !== i) })}
            />
          </div>
        ))}
        <Button
          kind="ghost"
          size="sm"
          renderIcon={Add}
          onClick={() =>
            update({ filters: [...filters, { column: "period", op: "eq", value: "" }] })
          }
        >
          {t("views.addFilter")}
        </Button>
      </FormGroup>

      <FormGroup legendText={t("views.derived")}>
        {derived.map((d, i) => {
          const set = (patch: Partial<Derived>) =>
            update({ derived: derived.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
          const argCount = ONE_ARG.includes(d.op) ? 1 : 2;
          return (
            <div key={`d-${String(i)}`} className="cm-row-actions">
              <TextInput
                id={`d-label-${String(i)}`}
                size="sm"
                labelText={t("views.name")}
                value={d.label ?? ""}
                onChange={(e) => set({ label: e.target.value })}
              />
              <TextInput
                id={`d-code-${String(i)}`}
                size="sm"
                labelText={t("views.code")}
                value={d.code}
                onChange={(e) => set({ code: e.target.value })}
              />
              <Select
                id={`d-op-${String(i)}`}
                size="sm"
                labelText={t("views.operation")}
                value={d.op}
                onChange={(e) => {
                  const op = e.target.value;
                  if (isOneOf(DERIVED_OPS, op))
                    set({ op, args: d.args.slice(0, ONE_ARG.includes(op) ? 1 : 2) });
                }}
              >
                {DERIVED_OPS.map((op) => (
                  <SelectItem key={op} value={op} text={t(`views.derivedOps.${op}`)} />
                ))}
              </Select>
              {Array.from({ length: argCount }, (_v, a) => {
                const arg = d.args[a] ?? {};
                const setArg = (next: Derived["args"][number]) => {
                  const args = [...d.args];
                  args[a] = next;
                  set({ args });
                };
                return arg.column !== undefined || a === 0 ? (
                  columnSelect(
                    `d-arg-${String(i)}-${String(a)}`,
                    t("views.argument", { n: a + 1 }),
                    arg.column ?? "",
                    (column) => setArg({ column }),
                    base,
                  )
                ) : (
                  <NumberInput
                    key={`d-arg-${String(i)}-${String(a)}`}
                    id={`d-arg-${String(i)}-${String(a)}`}
                    size="sm"
                    label={t("views.argument", { n: a + 1 })}
                    value={typeof arg.value === "number" ? arg.value : 0}
                    onChange={(_e, { value }) => setArg({ value: Number(value) })}
                  />
                );
              })}
              {argCount === 2 && (
                <Button
                  kind="ghost"
                  size="sm"
                  onClick={() => {
                    const second = d.args[1] ?? {};
                    const args = [...d.args];
                    args[1] =
                      second.column !== undefined
                        ? { value: 0 }
                        : { column: base[0]?.code ?? "period" };
                    set({ args });
                  }}
                >
                  {d.args[1]?.column !== undefined ? t("views.useNumber") : t("views.useColumn")}
                </Button>
              )}
              <Button
                kind="ghost"
                size="sm"
                hasIconOnly
                renderIcon={TrashCan}
                iconDescription={t("views.remove")}
                onClick={() => update({ derived: derived.filter((_x, j) => j !== i) })}
              />
            </div>
          );
        })}
        <Button
          kind="ghost"
          size="sm"
          renderIcon={Add}
          onClick={() =>
            update({
              derived: [
                ...derived,
                {
                  code: `calc${String(derived.length + 1)}`,
                  op: "pct",
                  args: [{ column: "" }, { column: "" }],
                },
              ],
            })
          }
        >
          {t("views.addDerived")}
        </Button>
      </FormGroup>

      <FormGroup legendText={t("views.groupBy")}>
        {columns.map((c) => (
          <Checkbox
            key={c.code}
            id={`group-${c.code}`}
            labelText={c.label}
            checked={groupBy.includes(c.code)}
            onChange={(_event, { checked }) =>
              update({
                group_by: checked ? [...groupBy, c.code] : groupBy.filter((v) => v !== c.code),
              })
            }
          />
        ))}
      </FormGroup>

      <FormGroup legendText={t("views.aggregates")}>
        {aggregates.map((a, i) => {
          const set = (patch: Partial<Aggregate>) =>
            update({ aggregates: aggregates.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
          return (
            <div key={`a-${String(i)}`} className="cm-row-actions">
              <Select
                id={`a-fn-${String(i)}`}
                size="sm"
                labelText={t("views.function")}
                value={a.fn}
                onChange={(e) => {
                  const fn = e.target.value;
                  if (isOneOf(FNS, fn)) set({ fn });
                }}
              >
                {FNS.map((fn) => (
                  <SelectItem key={fn} value={fn} text={t(`views.fns.${fn}`)} />
                ))}
              </Select>
              {columnSelect(
                `a-col-${String(i)}`,
                t("views.column"),
                a.column ?? "",
                (column) => set({ column: column || undefined }),
                columns,
                a.fn === "count",
              )}
              <TextInput
                id={`a-label-${String(i)}`}
                size="sm"
                labelText={t("views.name")}
                value={a.label ?? ""}
                onChange={(e) => set({ label: e.target.value })}
              />
              <TextInput
                id={`a-code-${String(i)}`}
                size="sm"
                labelText={t("views.code")}
                value={a.code}
                onChange={(e) => set({ code: e.target.value })}
              />
              <Button
                kind="ghost"
                size="sm"
                hasIconOnly
                renderIcon={TrashCan}
                iconDescription={t("views.remove")}
                onClick={() => update({ aggregates: aggregates.filter((_x, j) => j !== i) })}
              />
            </div>
          );
        })}
        <Button
          kind="ghost"
          size="sm"
          renderIcon={Add}
          onClick={() =>
            update({
              aggregates: [
                ...aggregates,
                { code: `total${String(aggregates.length + 1)}`, fn: "count" },
              ],
            })
          }
        >
          {t("views.addAggregate")}
        </Button>
      </FormGroup>

      <FormGroup legendText={t("views.sort")}>
        <div className="cm-row-actions">
          {columnSelect(
            "sort-column",
            t("views.column"),
            sort?.column ?? "",
            (column) => update({ sort: column ? [{ column, desc: sort?.desc ?? false }] : [] }),
            outputs,
            true,
          )}
          <Checkbox
            id="sort-desc"
            labelText={t("views.descending")}
            disabled={!sort}
            checked={sort?.desc ?? false}
            onChange={(_event, { checked }) =>
              sort && update({ sort: [{ column: sort.column, desc: checked }] })
            }
          />
        </div>
      </FormGroup>

      {error && <Notice kind="error">{error}</Notice>}
      {saved && <Notice kind="success">{t("views.saved")}</Notice>}
      <div className="cm-row-actions">
        <Button kind="tertiary" size="md" disabled={busy} onClick={() => void preview()}>
          {t("views.preview")}
        </Button>
        <Button size="md" disabled={busy} onClick={() => void save()}>
          {t("views.save")}
        </Button>
      </div>
      {result && <ViewResults result={result} label={view.name} />}
      <ChartsPanel key={chartsKey} viewId={view.id} canEdit={canChart} />
      <FeedsPanel key={`feeds-${String(chartsKey)}`} viewId={view.id} canEdit={canFeed} />
    </Section>
  );
}
