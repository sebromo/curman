import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
import { useTranslation } from "react-i18next";

import { EmptyState, Notice } from "@/design-system";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";
import type { Formatters } from "@/shared/i18n/format";

export type ViewResult = components["schemas"]["ViewResult"];
type ViewColumn = components["schemas"]["ViewColumn"];

function show(value: unknown, column: ViewColumn, format: Formatters, yes: string, no: string) {
  if (value === null || value === undefined || value === "") return "—";
  if (column.type === "number" && typeof value === "number") return format.number(value);
  if (column.type === "date" && typeof value === "string") return format.day(value);
  if (typeof value === "boolean") return value ? yes : no;
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** A view's output as a Carbon table, numbers and dates formatted for the reader. */
export default function ViewResults({ result, label }: { result: ViewResult; label: string }) {
  const { t } = useTranslation("masterTables");
  const { t: common } = useTranslation();
  const format = useFormatters();
  if (result.rows.length === 0) return <EmptyState title={t("views.noRows")} />;
  return (
    <>
      <TableContainer>
        <Table size="sm" aria-label={label}>
          <TableHead>
            <TableRow>
              {result.columns.map((c) => (
                <TableHeader key={c.code}>{c.label}</TableHeader>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {result.rows.map((row, index) => (
              <TableRow key={`r-${String(index)}`}>
                {result.columns.map((c) => (
                  <TableCell key={c.code}>
                    {show(row[c.code], c, format, common("table.yes"), common("table.no"))}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {result.truncated && (
        <Notice kind="info">{t("views.truncated", { count: result.rows.length })}</Notice>
      )}
    </>
  );
}
