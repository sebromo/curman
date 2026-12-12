import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export const QUALITY = "/api/v1/quality";
export type QualityProcess = components["schemas"]["QualityProcess"];
export type Readiness = components["schemas"]["Readiness"];
export type StatusChange = components["schemas"]["StatusChange"];

export const KINDS = ["self_evaluation", "accreditation", "qualified_registration"] as const;
export const SUBJECTS = ["program", "institution"] as const;
export const REQUIREMENT_STATUSES = [
  "not_started",
  "in_progress",
  "ready",
  "not_applicable",
] as const;
export const FINDING_KINDS = ["strength", "weakness", "observation"] as const;
export const PARTICIPANT_ROLES = [
  "coordinator",
  "member",
  "evaluator",
  "reviewer",
  "informant",
  "external_peer",
] as const;
export const DECISION_OUTCOMES = ["granted", "renewed", "denied", "other"] as const;

export const getProcess = (id: number) =>
  apiRequest<QualityProcess>(`${QUALITY}/processes/${String(id)}/`);
export const getReadiness = (id: number) =>
  apiRequest<Readiness>(`${QUALITY}/processes/${String(id)}/readiness/`);
export const getHistory = (id: number) =>
  apiRequest<StatusChange[]>(`${QUALITY}/processes/${String(id)}/history/`);
export const processAction = (id: number, action: string, body?: unknown) =>
  apiRequest<unknown>(`${QUALITY}/processes/${String(id)}/${action}/`, { method: "POST", body });
