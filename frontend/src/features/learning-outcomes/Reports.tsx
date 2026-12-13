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
  if (!row) return <span className="muted">{t("reports.notAssessed")}</span>;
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
  const raps = Object.keys(data.matrix).sort();
  const raas = [...new Set(raps.flatMap((rap) => Object.keys(data.matrix[rap] ?? {})))].sort();
  return (
    <>
      <p className="muted">
        {t("reports.totals", {
          raps: data.totals.raps,
          raas: data.totals.raas,
          mappings: data.totals.mappings,
        })}
      </p>
      {raps.length === 0 ? (
        <p className="muted">{t("reports.emptyMatrix")}</p>
      ) : (
        <div className="table-wrap">
          <table>
            <caption>{t("reports.matrix")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("reports.rap")}</th>
                {raas.map((raa) => (
                  <th key={raa} scope="col">
                    {raa}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {raps.map((rap) => (
                <tr key={rap}>
                  <th scope="row">{rap}</th>
                  {raas.map((raa) => (
                    <td key={raa}>{data.matrix[rap]?.[raa] ?? ""}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <CodeList label={t("reports.unmappedRaps")} codes={data.unmapped_raps} />
      <CodeList label={t("reports.singleSupport")} codes={data.single_support_raps} />
      <CodeList label={t("reports.unmappedRaas")} codes={data.unmapped_raas} />
      <CodeList label={t("reports.coursesWithoutRaa")} codes={data.courses_without_raa} />
    </>
  );
}

function AchievementView({ data }: { data: Achievement }) {
  const { t } = useTranslation("outcomes");
  return (
    <>
      <p className="muted">{t("reports.achievementNote")}</p>
      <CodeList label={t("reports.belowTarget")} codes={data.summary.below_target} />
      <CodeList label={t("reports.notAssessedList")} codes={data.summary.not_assessed} />
      <CodeList label={t("reports.withoutTarget")} codes={data.summary.without_target} />
      {data.outcomes.length === 0 ? (
        <p className="muted">{t("reports.emptyOutcomes")}</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("columns.code")}</th>
                <th scope="col">{t("columns.kind")}</th>
                <th scope="col">{t("columns.course")}</th>
                <th scope="col">{t("columns.target")}</th>
                <th scope="col">{t("reports.latest")}</th>
                <th scope="col">{t("reports.met")}</th>
                <th scope="col">{t("reports.indicative")}</th>
                <th scope="col">{t("reports.history")}</th>
              </tr>
            </thead>
            <tbody>
              {data.outcomes.map((row) => (
                <tr key={row.id}>
                  <td>{row.code}</td>
                  <td>{t(`enums.kind.${row.kind}`)}</td>
                  <td>{row.course ?? "—"}</td>
                  <td>{row.target ?? "—"}</td>
                  <td>
                    <Latest row={row.latest} />
                  </td>
                  <td>{row.met === null ? "—" : row.met ? t("reports.yes") : t("reports.no")}</td>
                  <td>{row.indicative_from_raa ?? "—"}</td>
                  <td>{row.history.length}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function TraceabilityView({ rows }: { rows: TraceRow[] }) {
  const { t } = useTranslation("outcomes");
  if (rows.length === 0) return <p className="muted">{t("reports.emptyOutcomes")}</p>;
  return (
    <ul className="tree">
      {rows.map((rap) => (
        <li key={rap.code}>
          <p>
            <strong>{rap.code}</strong> — {rap.description}
          </p>
          <p className="muted">
            {t("reports.alignedTo")}:{" "}
            {rap.alignments.length
              ? rap.alignments
                  .map(
                    (a) =>
                      `${a.framework} ${a.node} (${t(`enums.verification.${a.verification_status}`, { defaultValue: a.verification_status })})`,
                  )
                  .join("; ")
              : t("reports.none")}
            {" · "}
            {t("reports.latest")}: <Latest row={rap.latest} />
            {" · "}
            {t("reports.evidence", { count: rap.evidence })}
          </p>
          {rap.supporting.length === 0 ? (
            <p className="warning">{t("reports.noSupport")}</p>
          ) : (
            <ul>
              {rap.supporting.map((raa) => (
                <li key={raa.code}>
                  {raa.code} · {raa.course ?? "—"} {raa.course_name ?? ""} · {raa.level} ·{" "}
                  <Latest row={raa.latest} /> · {t("reports.evidence", { count: raa.evidence })}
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
    <section className="card" aria-labelledby="outcome-reports">
      <h2 id="outcome-reports">{t("sections.reports")}</h2>
      <div role="tablist" aria-label={t("sections.reports")} className="tabs">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            onClick={() => {
              setError(null);
              setTab(name);
            }}
          >
            {t(`reports.tabs.${name}`)}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : current === null ? (
          <p className="muted">{t("reports.loading")}</p>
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
