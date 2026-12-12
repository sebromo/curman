import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

export type InstitutionProfile = components["schemas"]["InstitutionProfile"];

export const INSTITUTION_ENDPOINT = "/api/v1/organization/institution/";
export const LOGO_ENDPOINT = "/api/v1/organization/institution/logo/";

/** The configured profile, or null while the institution has not been configured. */
export async function getInstitution(): Promise<InstitutionProfile | null> {
  const profile = await apiRequest<InstitutionProfile | undefined>(INSTITUTION_ENDPOINT);
  return profile ?? null;
}
