import { apiRequest } from "@/shared/api/client";
import { api, unwrap } from "@/shared/api/typed";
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

export type Course = components["schemas"]["Course"];
export type Criterion = components["schemas"]["AssessmentCriterion"];
export type Descriptor = components["schemas"]["CriterionDescriptor"];
export type MasteryLevel = components["schemas"]["MasteryLevel"];

/** Courses of a curriculum version (a version holds a bounded number of courses). */
export const listCourses = async (version: number): Promise<Course[]> =>
  (
    await unwrap(
      api.GET("/api/v1/curriculum/courses/", {
        params: { query: { version: String(version), limit: 500 } },
      }),
    )
  ).results;

/** Instruments, criteria, descriptors and scale levels of one course, to draw its rubrics. */
export async function rubricData(course: number) {
  const [instruments, criteria, descriptors] = await Promise.all([
    unwrap(
      api.GET("/api/v1/learning-outcomes/instruments/", {
        params: { query: { course: String(course), limit: 200 } },
      }),
    ),
    unwrap(
      api.GET("/api/v1/learning-outcomes/criteria/", {
        params: { query: { instrument__course: String(course), limit: 500 } },
      }),
    ),
    unwrap(
      api.GET("/api/v1/learning-outcomes/descriptors/", {
        params: { query: { criterion__instrument__course: String(course), limit: 1000 } },
      }),
    ),
  ]);
  const levels = await unwrap(
    api.GET("/api/v1/learning-outcomes/mastery-levels/", { params: { query: { limit: 500 } } }),
  );
  return {
    instruments: instruments.results,
    criteria: criteria.results,
    descriptors: descriptors.results,
    levels: levels.results,
  };
}
