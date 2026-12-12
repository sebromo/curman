import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export type Criterion = components["schemas"]["Criterion"];
export type ScaleLevel = components["schemas"]["ScaleLevel"];
export type Score = components["schemas"]["Score"];
export type Progress = components["schemas"]["Progress"];

interface Page<T> {
  count: number;
  results: T[];
}

export const BASE = "/api/v1/evaluation";

export async function listAll<T>(path: string): Promise<T[]> {
  const page = await apiRequest<Page<T>>(`${path}${path.includes("?") ? "&" : "?"}limit=1000`);
  return page.results;
}

export const post = (path: string, body: unknown = {}) =>
  apiRequest(path, { method: "POST", body });
