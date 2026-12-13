import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export type Coverage = components["schemas"]["Coverage"];
export type Achievement = components["schemas"]["Achievement"];
export type AssessmentRow = components["schemas"]["AssessmentRow"];
export type TraceRow = components["schemas"]["TraceRow"];
export type CurriculumVersion = components["schemas"]["Version"];

interface Page<T> {
  count: number;
  results: T[];
}

export const BASE = "/api/v1/learning-outcomes";

export async function listVersions(): Promise<CurriculumVersion[]> {
  const page = await apiRequest<Page<CurriculumVersion>>("/api/v1/curriculum/versions/?limit=500");
  return page.results;
}

export const report = <T>(name: "coverage" | "achievement" | "traceability", version: number) =>
  apiRequest<T>(`${BASE}/outcomes/${name}/?curriculum_version=${version}`);
