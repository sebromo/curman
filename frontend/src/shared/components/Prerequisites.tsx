import {
  ArrowRight,
  CheckmarkFilled,
  CircleDash,
  Locked,
  WarningAltFilled,
} from "@carbon/icons-react";
import { Button } from "@carbon/react";
import { useId } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

/**
 * complete: usable records exist · missing: none exist · inactive_only: records exist but none is
 * active/eligible · no_permission: the user cannot see or configure it · unavailable: its
 * module is disabled.
 */
export type PrerequisiteStatus =
  "complete" | "missing" | "inactive_only" | "no_permission" | "unavailable";

export interface Prerequisite {
  key: string;
  label: string;
  status: PrerequisiteStatus;
  /** Where to configure it; offered only when the user may go there. */
  to?: string;
}

/** Icon states: a prerequisite status, or "locked" (waits for another section). */
export type IconStatus = PrerequisiteStatus | "locked";

const ICONS = {
  locked: Locked,
  complete: CheckmarkFilled,
  missing: CircleDash,
  inactive_only: WarningAltFilled,
  no_permission: Locked,
  unavailable: Locked,
} as const;

/** Status icon shared by the prerequisites screen and the institution hub. */
export function StatusIcon({ status }: { status: IconStatus }) {
  const { t } = useTranslation();
  const Icon = ICONS[status];
  return (
    <Icon
      className={`cm-status-icon cm-status-icon--${status}`}
      aria-label={t(`prerequisites.status.${status}`)}
      role="img"
    />
  );
}

/**
 * Shown instead of a form whose required base is not in place: what is needed, the state of
 * each item and a direct way to configure it. Nothing is lost, because it is shown before the
 * user starts typing.
 */
export default function Prerequisites({
  action,
  items,
  onDone,
}: {
  /** What the user is trying to do, e.g. "Create an organizational unit". */
  action: string;
  items: Prerequisite[];
  /** Offered when the user can come back without navigating (e.g. "Check again"). */
  onDone?: { label: string; run: () => void };
}) {
  const { t } = useTranslation();
  const headingId = useId();
  const pending = items.filter((item) => item.status !== "complete");
  return (
    <section className="cm-prerequisites" aria-labelledby={headingId}>
      <p className="cm-prerequisites__action">{action}</p>
      <h3 id={headingId} className="cm-prerequisites__title">
        {t("prerequisites.title", { count: pending.length })}
      </h3>
      <ol className="cm-prerequisites__list">
        {items.map((item) => (
          <li key={item.key} className={`cm-prerequisites__item is-${item.status}`}>
            <StatusIcon status={item.status} />
            <span className="cm-prerequisites__label">
              {item.label}
              <span className="cm-prerequisites__state">
                {t(`prerequisites.status.${item.status}`)}
              </span>
            </span>
            {item.status !== "complete" && item.to && (
              <Button as={Link} to={item.to} size="sm" kind="tertiary" renderIcon={ArrowRight}>
                {t("prerequisites.configure")}
              </Button>
            )}
          </li>
        ))}
      </ol>
      {onDone && (
        <Button size="sm" kind="ghost" onClick={onDone.run}>
          {onDone.label}
        </Button>
      )}
    </section>
  );
}
