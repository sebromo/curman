/**
 * Semantic tones for record states. Administrative states (draft, published, closed…) and review
 * states (pending, verified, rejected…) map to a tone; the tone fixes the Carbon tag colour and
 * an icon, so state is never conveyed by colour alone. Academic assessments (scores, judgments)
 * are NOT states and must not use these tags.
 */
export type StatusTone =
  "neutral" | "info" | "progress" | "review" | "success" | "warning" | "danger";

const TONES: Record<string, StatusTone> = {
  // institutional setup sections
  complete: "success",
  missing: "neutral",
  inactive_only: "warning",
  locked: "neutral",
  no_permission: "neutral",
  // neutral: not started, finished without outcome, or historical
  draft: "neutral",
  archived: "neutral",
  superseded: "neutral",
  retired: "neutral",
  cancelled: "neutral",
  closed: "neutral",
  inactive: "neutral",
  not_applicable: "neutral",
  // progress: work under way
  planning: "progress",
  active: "progress",
  in_progress: "progress",
  evidence_collection: "progress",
  evaluation: "progress",
  consolidation: "progress",
  open: "progress",
  // review: waiting for someone's decision
  review: "review",
  in_review: "review",
  completed: "review", // improvement action executed, awaiting verification
  submitted: "info",
  // success: decided favourably / valid
  approved: "success",
  published: "success",
  verified: "success",
  ready: "success",
  applied: "success",
  institutionally_validated: "success",
  officially_verified: "success",
  in_force: "success",
  met: "success",
  // warning: needs attention
  pending: "warning",
  pending_validation: "warning",
  unverified: "warning",
  partial: "warning",
  unknown: "warning",
  // danger: negative outcome
  rejected: "danger",
  overdue: "danger",
  failed: "danger",
  expired: "danger",
  repealed: "danger",
  derogated: "danger",
  not_met: "danger",
};

export function statusTone(code: string | null | undefined): StatusTone {
  return (code && TONES[code]) || "neutral";
}
