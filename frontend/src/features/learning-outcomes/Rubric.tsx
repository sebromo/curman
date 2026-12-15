import { useQuery } from "@tanstack/react-query";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@carbon/react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/shared/api/client";
import { queryClient } from "@/shared/api/query";

import { rubricData } from "./api";

/** Read-only rubric grid per instrument of a course: criteria × mastery levels of its scale.
 * `revision` changes whenever the course design changes, so the grid is fetched again. */
export default function Rubric({ course, revision }: { course: number; revision: number }) {
  const { t } = useTranslation("outcomes");
  const query = useQuery(
    { queryKey: ["outcomes-rubric", course, revision], queryFn: () => rubricData(course) },
    queryClient,
  );
  if (query.isPending) return <p className="cm-muted">{t("rubric.loading")}</p>;
  if (query.isError) {
    return (
      <p className="cm-error" role="alert">
        {query.error instanceof ApiError ? query.error.message : t("errors.generic")}
      </p>
    );
  }
  const { instruments, criteria, descriptors, levels } = query.data;
  if (instruments.length === 0) return null;
  return (
    <section className="cm-section" aria-labelledby="outcome-rubrics">
      <h2 id="outcome-rubrics">{t("sections.rubric")}</h2>
      {instruments.map((instrument) => {
        const rows = criteria.filter((c) => c.instrument === instrument.id);
        const columns = levels
          .filter((l) => l.scale === instrument.scale)
          .sort((a, b) => a.order - b.order);
        const cell = (criterion: number, level: number) =>
          descriptors.find((d) => d.criterion === criterion && d.level === level)?.description ??
          "";
        return (
          <div key={instrument.id} className="cm-table-scroll">
            {instrument.scale === null ? (
              <p className="cm-muted">
                {instrument.name}: {t("rubric.noScale")}
              </p>
            ) : rows.length === 0 ? (
              <p className="cm-muted">
                {instrument.name}: {t("rubric.empty")}
              </p>
            ) : (
              <Table size="sm">
                <caption>{instrument.name}</caption>
                <TableHead>
                  <TableRow>
                    <TableHeader scope="col">{t("columns.criterion")}</TableHeader>
                    {columns.map((level) => (
                      <TableHeader key={level.id} scope="col">
                        {level.name}
                      </TableHeader>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.map((criterion) => (
                    <TableRow key={criterion.id}>
                      <TableHeader scope="row">{criterion.statement}</TableHeader>
                      {columns.map((level) => (
                        <TableCell key={level.id}>{cell(criterion.id, level.id)}</TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </div>
        );
      })}
    </section>
  );
}
