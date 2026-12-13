import {
  CheckmarkFilled,
  CircleDash,
  ErrorFilled,
  InProgress,
  Information,
  Pending,
  WarningAlt,
} from "@carbon/icons-react";
import { Tag } from "@carbon/react";

import { statusTone } from "../status";
import type { StatusTone } from "../status";

const APPEARANCE: Record<
  StatusTone,
  {
    type: "gray" | "blue" | "cyan" | "purple" | "green" | "warm-gray" | "red";
    icon: typeof CheckmarkFilled;
  }
> = {
  neutral: { type: "gray", icon: CircleDash },
  info: { type: "blue", icon: Information },
  progress: { type: "cyan", icon: InProgress },
  review: { type: "purple", icon: Pending },
  success: { type: "green", icon: CheckmarkFilled },
  warning: { type: "warm-gray", icon: WarningAlt },
  danger: { type: "red", icon: ErrorFilled },
};

interface Props {
  /** Machine code of the state, e.g. "pending_validation"; selects tone and icon. */
  status: string | null | undefined;
  /** Translated label shown to the user. */
  label: string;
  /** Override the tone derived from the code. */
  tone?: StatusTone;
  size?: "sm" | "md";
}

/** A record's administrative or review state: coloured tag + icon + text. */
export default function StatusTag({ status, label, tone, size = "sm" }: Props) {
  const { type, icon } = APPEARANCE[tone ?? statusTone(status)];
  return (
    <Tag type={type} size={size} renderIcon={icon} className="cm-status-tag">
      {label}
    </Tag>
  );
}
