import type { components } from "@/shared/api/schema";

export const BASE = "/api/v1/regulatory";

export type Instrument = components["schemas"]["RegulatoryInstrument"];
export type TreeNode = components["schemas"]["FrameworkTreeNode"];
export type Resolution = components["schemas"]["ApplicabilityResolution"];
export type ProcessType = components["schemas"]["ProcessType"];
export type Rule = components["schemas"]["ApplicabilityRule"];
export type InstrumentDocument = components["schemas"]["InstrumentDocument"];

export const ACCESS_KINDS = [
  "official_publisher",
  "official_compilation",
  "secondary_copy",
] as const;

/** Records whose verification status can be changed, and their collection endpoint. */
export const TARGET_PATHS = {
  instrument: "instruments",
  version: "versions",
  node: "nodes",
  rule: "rules",
} as const;
export type VerifyTarget = keyof typeof TARGET_PATHS;

export const VERIFICATION_STATUSES = [
  "pending_validation",
  "institutionally_validated",
  "officially_verified",
] as const;

export interface Page<T> {
  count: number;
  results: T[];
}

export const VALIDATE_PERMISSION = "regulatory_framework.validate_content";
export const OFFICIAL_PERMISSION = "regulatory_framework.verify_officially";
export const CHANGE_VERSION_PERMISSION = "regulatory_framework.change_frameworkversion";
export const PUBLISH_PERMISSION = "regulatory_framework.publish_frameworkversion";
export const RECORD_PERMISSION = "regulatory_framework.add_resolutionrecord";
export const ADD_DOCUMENT_PERMISSION = "regulatory_framework.add_instrumentdocument";
export const VIEW_DOCUMENT_PERMISSION = "regulatory_framework.view_instrumentdocument";
