import type { components } from "@/shared/api/schema";
import { api, unwrap } from "@/shared/api/typed";

export const INDICATORS = "/api/v1/indicators";

export type IndicatorDefinition = components["schemas"]["IndicatorDefinition"];
export type IndicatorObservation = components["schemas"]["IndicatorObservation"];
export type ObservationRevision = components["schemas"]["IndicatorObservationRevision"];

export const getDefinition = (id: number) =>
  unwrap(api.GET("/api/v1/indicators/definitions/{id}/", { params: { path: { id } } }));
export const createDefinitionVersion = (id: number, change_reason: string) =>
  unwrap(
    api.POST("/api/v1/indicators/definitions/{id}/new-version/", {
      params: { path: { id } },
      body: { change_reason },
    }),
  );
export const getObservationRevisions = (id: number, offset: number) =>
  unwrap(
    api.GET("/api/v1/indicators/observations/{id}/revisions/", {
      params: { path: { id }, query: { limit: 10, offset } },
    }),
  );
