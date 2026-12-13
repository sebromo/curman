import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { useFormatters } from "@/shared/i18n/format";

export interface TrendPoint {
  period: string;
  value: number;
  version: number;
}

interface Reference {
  label: string;
  value: number;
}

const W = 640;
const H = 240;
const PAD = { top: 16, right: 96, bottom: 32, left: 56 };

/**
 * One indicator over time: a 2px line with 8px markers, dashed reference lines (target,
 * baseline) labelled directly, a hover tooltip and a data table as the accessible view.
 * Points of a different definition version are drawn hollow: they are not directly comparable.
 */
export default function TrendChart({
  points,
  references,
  unit,
}: {
  points: TrendPoint[];
  references: Reference[];
  unit: string;
}) {
  const { t } = useTranslation("indicators");
  const format = useFormatters();
  const titleId = useId();
  const [hover, setHover] = useState<number | null>(null);
  if (points.length === 0) return null;

  const values = [...points.map((p) => p.value), ...references.map((r) => r.value)];
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) {
    min -= 1;
    max += 1;
  }
  const span = max - min;
  min -= span * 0.1;
  max += span * 0.1;
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (i: number) =>
    PAD.left + (points.length === 1 ? plotW / 2 : (i * plotW) / (points.length - 1));
  const y = (v: number) => PAD.top + plotH - ((v - min) / (max - min)) * plotH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => min + f * (max - min));
  const latestVersion = points[points.length - 1]?.version;
  const path = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${String(x(i))},${String(y(p.value))}`)
    .join(" ");
  const active = hover === null ? null : points[hover];

  return (
    <figure className="cm-trend">
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        role="img"
        aria-labelledby={titleId}
        onMouseLeave={() => setHover(null)}
      >
        <title id={titleId}>{t("trend.chartTitle", { count: points.length })}</title>
        {ticks.map((v) => (
          <g key={v}>
            <line className="cm-trend__grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
            <text className="cm-trend__axis" x={PAD.left - 8} y={y(v) + 4} textAnchor="end">
              {format.number(Number(v.toFixed(2)))}
            </text>
          </g>
        ))}
        {references.map((r) => (
          <g key={r.label}>
            <line
              className="cm-trend__ref"
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(r.value)}
              y2={y(r.value)}
            />
            <text className="cm-trend__label" x={W - PAD.right + 6} y={y(r.value) + 4}>
              {r.label}
            </text>
          </g>
        ))}
        <path className="cm-trend__line" d={path} />
        {active && hover !== null && (
          <line
            className="cm-trend__cross"
            x1={x(hover)}
            x2={x(hover)}
            y1={PAD.top}
            y2={PAD.top + plotH}
          />
        )}
        {points.map((p, i) => (
          <g key={p.period}>
            <circle
              className={
                p.version === latestVersion ? "cm-trend__dot" : "cm-trend__dot cm-trend__dot--other"
              }
              cx={x(i)}
              cy={y(p.value)}
              r={4}
            />
            <rect
              x={x(i) - plotW / Math.max(points.length, 1) / 2}
              y={PAD.top}
              width={plotW / Math.max(points.length, 1)}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHover(i)}
            />
            <text className="cm-trend__axis" x={x(i)} y={H - 10} textAnchor="middle">
              {p.period}
            </text>
          </g>
        ))}
      </svg>
      {active && (
        <div className="cm-trend__tooltip" role="status">
          <strong>{active.period}</strong>: {format.number(active.value)} {unit}
          {active.version !== latestVersion &&
            ` · ${t("trend.otherVersion", { version: active.version })}`}
        </div>
      )}
    </figure>
  );
}
