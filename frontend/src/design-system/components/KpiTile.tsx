import { ArrowRight } from "@carbon/icons-react";
import { ClickableTile, Tile } from "@carbon/react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";

interface Props {
  label: string;
  /** Already formatted value from real data. Never a placeholder. */
  value: string;
  /** What the number means and where it comes from (source, scope, period). */
  detail?: ReactNode;
  /** Route of the list that explains the number. */
  to?: string;
  attention?: boolean;
}

/** A single indicator answering one question, linked to the records behind it. */
export default function KpiTile({ label, value, detail, to, attention = false }: Props) {
  const navigate = useNavigate();
  const content = (
    <>
      <p className="cm-kpi__label">{label}</p>
      <p className="cm-kpi__value">{value}</p>
      {detail && <p className="cm-kpi__detail">{detail}</p>}
      {to && <ArrowRight aria-hidden="true" />}
    </>
  );
  const className = `cm-kpi${attention ? " cm-kpi--attention" : ""}`;
  if (!to) return <Tile className={className}>{content}</Tile>;
  return (
    <ClickableTile
      className={className}
      href={to}
      onClick={(event) => {
        event.preventDefault();
        void navigate(to);
      }}
    >
      {content}
    </ClickableTile>
  );
}
