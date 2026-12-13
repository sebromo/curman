import { apiRequest } from "@/shared/api/client";

export const INDICATORS = "/api/v1/indicators";

export interface IndicatorDefinition {
  id: number;
  code: string;
  version: number;
  name: string;
  definition: string;
  dimension: string;
  measurement_type:
    "count" | "percentage" | "rate" | "average" | "ratio" | "currency" | "qualitative";
  unit: string;
  frequency: "monthly" | "quarterly" | "semester" | "annual" | "event_based" | "other";
  source: string;
  population: string;
  numerator_definition: string;
  denominator_definition: string;
  target: string | null;
  responsible_unit: number;
  responsible_unit_label: string;
  effective_from: string;
  effective_until: string | null;
  change_reason: string;
  status: "draft" | "published" | "retired";
  is_current: boolean;
  observation_count: number;
}

export interface ObservationRevision {
  id: number;
  revision: number;
  value: string | null;
  qualitative_value: string;
  numerator: string | null;
  denominator: string | null;
  source: string;
  notes: string;
  created_by_label: string;
  created_at: string;
}

export interface IndicatorObservation {
  id: number;
  definition: number;
  definition_code: string;
  definition_name: string;
  period: string;
  responsible_unit: number;
  unit_label: string;
  created_at: string;
  latest_revision: ObservationRevision | null;
}

export interface Page<T> {
  count: number;
  results: T[];
}

export const getDefinition = (id: number) =>
  apiRequest<IndicatorDefinition>(`${INDICATORS}/definitions/${String(id)}/`);
export const createDefinitionVersion = (id: number, change_reason: string) =>
  apiRequest<IndicatorDefinition>(`${INDICATORS}/definitions/${String(id)}/new-version/`, {
    method: "POST",
    body: { change_reason },
  });
export const getObservationRevisions = (id: number, offset: number) =>
  apiRequest<Page<ObservationRevision>>(
    `${INDICATORS}/observations/${String(id)}/revisions/?limit=10&offset=${String(offset)}`,
  );
