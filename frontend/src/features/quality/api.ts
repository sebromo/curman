import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export const QUALITY = "/api/v1/quality";
export type QualityProcess = components["schemas"]["QualityProcess"];
export type QualityProcessRequest = components["schemas"]["QualityProcessRequest"];
export type QualityProcessRelation = components["schemas"]["QualityProcessRelation"];
export type Finding = components["schemas"]["Finding"];
export type PaginatedFindingList = components["schemas"]["PaginatedFindingList"];
export type PaginatedQualityProcessList = components["schemas"]["PaginatedQualityProcessList"];
export type PaginatedQualityProcessRelationList =
  components["schemas"]["PaginatedQualityProcessRelationList"];
export type Program = components["schemas"]["Program"];
export type OrganizationalUnit = components["schemas"]["OrganizationalUnit"];
export type AcademicPeriod = components["schemas"]["AcademicPeriod"];
export type ProcessType = components["schemas"]["ProcessType"];
export type Readiness = components["schemas"]["Readiness"];
export type StatusChange = components["schemas"]["StatusChange"];

export const KINDS = ["self_evaluation", "accreditation", "qualified_registration"] as const;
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
export const getPreviousProcesses = (id: number) =>
  apiRequest<PaginatedQualityProcessRelationList>(
    `${QUALITY}/processes/${String(id)}/previous-processes/?limit=200`,
  );
export const getFindings = (id: number) =>
  apiRequest<PaginatedFindingList>(`${QUALITY}/findings/?process=${String(id)}&limit=200`);
export const processAction = (id: number, action: string, body?: unknown) =>
  apiRequest<unknown>(`${QUALITY}/processes/${String(id)}/${action}/`, { method: "POST", body });
export const updateProcess = (id: number, body: Partial<QualityProcessRequest>) =>
  apiRequest<QualityProcess>(`${QUALITY}/processes/${String(id)}/`, { method: "PATCH", body });
