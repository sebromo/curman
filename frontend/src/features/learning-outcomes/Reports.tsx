import {
  Tab,
  TabList,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tabs,
} from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/shared/api/client";
import { useFormatters } from "@/shared/i18n/format";

import { report } from "./api";
import type { Achievement, AssessmentRow, Coverage, TraceRow } from "./api";

type Tab = "coverage" | "achievement" | "traceability";
const TABS: Tab[] = ["coverage", "achievement", "traceability"];

function CodeList({ label, codes }: { label: string; codes: string[] }) {
  const { t } = useTranslation("outcomes");
  return (
    <p>
      <strong>{label}:</strong> {codes.length ? codes.join(", ") : t("reports.none")}
    </p>
  );
}

function Latest({ row }: { row: AssessmentRow | null }) {
  const { t } = useTranslation("outcomes");
  const format = useFormatters();
  if (!row) return <span className="cm-muted">{t("reports.notAssessed")}</span>;
  const rate =
    row.achievement_rate === null ? "" : ` · ${format.percent(row.achievement_rate / 100)}`;
  return (
    <span>
      {row.result ?? "—"} ({row.period}){rate}
    </span>
  );
}

function CoverageView({ data }: { data: Coverage }) {
  const { t } = useTranslation("outcomes");
  const program = Object.keys(data.matrix).sort();
  const course = [
    ...new Set(program.flatMap((code) => Object.keys(data.matrix[code] ?? {}))),
  ].sort();
  return (
    <>
      <p className="cm-muted">
        {t("reports.totals", {
          program: data.totals.program_outcomes,
          course: data.totals.course_outcomes,
          mappings: data.totals.mappings,
        })}{" "}
        {t("reports.designTotals", {
          units: data.totals.units,
          indicators: data.totals.indicators,
          contents: data.totals.contents,
        })}
      </p>
      {program.length === 0 ? (
        <p className="cm-muted">{t("reports.emptyMatrix")}</p>
      ) : (
        <div className="cm-table-scroll">
          <Table size="sm">
            <caption>{t("reports.matrix")}</caption>
            <TableHead>
              <TableRow>
                <TableHeader scope="col">{t("reports.programOutcome")}</TableHeader>
                {course.map((code) => (
                  <TableHeader key={code} scope="col">
                    {code}
                  </TableHeader>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {program.map((row) => (
                <TableRow key={row}>
                  <TableHeader scope="row">{row}</TableHeader>
                  {course.map((col) => (
                    <TableCell key={col}>{data.matrix[row]?.[col] ?? ""}</TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <CodeList label={t("reports.unmappedProgram")} codes={data.unmapped_program_outcomes} />
      <CodeList label={t("reports.singleSupport")} codes={data.single_support_program_outcomes} />
      <CodeList label={t("reports.unmappedCourse")} codes={data.unmapped_course_outcomes} />
      <CodeList label={t("reports.coursesWithoutOutcomes")} codes={data.courses_without_outcomes} />
      <CodeList
        label={t("reports.courseOutcomesWithoutUnits")}
        codes={data.course_outcomes_without_units}
      />
      <CodeList label={t("reports.unitsWithoutIndicators")} codes={data.units_without_indicators} />
      <CodeList
        label={t("reports.indicatorsWithoutContent")}
        codes={data.indicators_without_content}
      />
      <CodeList
        label={t("reports.indicatorsWithoutCriteria")}
        codes={data.indicators_without_criteria}
      />
    </>
  );
}

function AchievementView({ data }: { data: Achievement }) {
  const { t } = useTranslation("outcomes");
  return (
    <>
      <p className="cm-muted">{t("reports.achievementNote")}</p>
      <CodeList label={t("reports.belowTarget")} codes={data.summary.below_target} />
      <CodeList label={t("reports.notAssessedList")} codes={data.summary.not_assessed} />
      <CodeList label={t("reports.withoutTarget")} codes={data.summary.without_target} />
      {data.outcomes.length === 0 ? (
        <p className="cm-muted">{t("reports.emptyOutcomes")}</p>
      ) : (
        <div className="cm-table-scroll">
          <Table size="sm">
            <TableHead>
              <TableRow>
                <TableHeader scope="col">{t("columns.code")}</TableHeader>
                <TableHeader scope="col">{t("columns.scope")}</TableHeader>
                <TableHeader scope="col">{t("columns.course")}</TableHeader>
                <TableHeader scope="col">{t("columns.target")}</TableHeader>
                <TableHeader scope="col">{t("reports.latest")}</TableHeader>
                <TableHeader scope="col">{t("reports.met")}</TableHeader>
                <TableHeader scope="col">{t("reports.indicative")}</TableHeader>
                <TableHeader scope="col">{t("reports.history")}</TableHeader>
              </TableRow>
            </TableHead>
            <TableBody>
              {data.outcomes.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>{row.code}</TableCell>
                  <TableCell>{t(`enums.scope.${row.scope}`)}</TableCell>
                  <TableCell>{row.course ?? "—"}</TableCell>
                  <TableCell>{row.target ?? "—"}</TableCell>
                  <TableCell>
                    <Latest row={row.latest} />
                  </TableCell>
                  <TableCell>
                    {row.met === null ? "—" : row.met ? t("reports.yes") : t("reports.no")}
                  </TableCell>
                  <TableCell>{row.indicative_from_courses ?? "—"}</TableCell>
                  <TableCell>{row.history.length}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}

function TraceabilityView({ rows }: { rows: TraceRow[] }) {
  const { t } = useTranslation("outcomes");
  if (rows.length === 0) return <p className="cm-muted">{t("reports.emptyOutcomes")}</p>;
  return (
    <ul className="cm-tree">
      {rows.map((program) => (
        <li key={program.code}>
          <p>
            <strong>{program.code}</strong> — {program.description}
          </p>
          <p className="cm-muted">
            {t("reports.alignedTo")}:{" "}
            {program.alignments.length
              ? program.alignments
                  .map(
                    (a) =>
                      `${a.framework} ${a.node} (${t(`enums.verification.${a.verification_status}`, { defaultValue: a.verification_status })})`,
                  )
                  .join("; ")
              : t("reports.none")}
            {" · "}
            {t("reports.latest")}: <Latest row={program.latest} />
            {" · "}
            {t("reports.evidence", { count: program.evidence })}
          </p>
          {program.supporting.length === 0 ? (
            <p className="cm-warning">{t("reports.noSupport")}</p>
          ) : (
            <ul>
              {program.supporting.map((co) => (
                <li key={co.code}>
                  {co.code} · {co.course ?? "—"} {co.course_name ?? ""} · {co.level} ·{" "}
                  <Latest row={co.latest} /> · {t("reports.evidence", { count: co.evidence })}
                  {co.units.length > 0 && (
                    <ul>
                      {co.units.map((unit) => (
                        <li key={unit.code}>
                          {t("reports.unitsLabel")}: {unit.code} {unit.name}
                          {unit.indicators.length > 0 && (
                            <ul>
                              {unit.indicators.map((indicator) => (
                                <li key={indicator.code}>
                                  {indicator.code} {indicator.statement}
                                  {indicator.contents.length > 0 &&
                                    ` · ${t("reports.contentsLabel")}: ${indicator.contents.join(", ")}`}
                                </li>
                              ))}
                            </ul>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Coverage, achievement and traceability reports of one curriculum version. */
export default function Reports({ version }: { version: number }) {
  const { t } = useTranslation("outcomes");
  const [tab, setTab] = useState<Tab>("coverage");
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [achievement, setAchievement] = useState<Achievement | null>(null);
  const [trace, setTrace] = useState<TraceRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const fail = (e: unknown) => {
      if (active) setError(e instanceof ApiError ? e.message : t("reports.error"));
    };
    if (tab === "coverage")
      report<Coverage>("coverage", version).then((d) => active && setCoverage(d), fail);
    if (tab === "achievement")
      report<Achievement>("achievement", version).then((d) => active && setAchievement(d), fail);
    if (tab === "traceability")
      report<TraceRow[]>("traceability", version).then((d) => active && setTrace(d), fail);
    return () => {
      active = false;
    };
  }, [tab, version, t]);

  const current = { coverage, achievement, traceability: trace }[tab];
  return (
    <section className="cm-section" aria-labelledby="outcome-reports">
      <h2 id="outcome-reports">{t("sections.reports")}</h2>
      <Tabs
        selectedIndex={TABS.indexOf(tab)}
        onChange={({ selectedIndex }) => {
          setError(null);
          setTab(TABS[selectedIndex] ?? tab);
        }}
      >
        <TabList aria-label={t("sections.reports")}>
          {TABS.map((name) => (
            <Tab key={name}>{t(`reports.tabs.${name}`)}</Tab>
          ))}
        </TabList>
      </Tabs>
      <div>
        {error ? (
          <p className="cm-error" role="alert">
            {error}
          </p>
        ) : current === null ? (
          <p className="cm-muted">{t("reports.loading")}</p>
        ) : tab === "coverage" && coverage ? (
          <CoverageView data={coverage} />
        ) : tab === "achievement" && achievement ? (
          <AchievementView data={achievement} />
        ) : trace ? (
          <TraceabilityView rows={trace} />
        ) : null}
      </div>
    </section>
  );
}
