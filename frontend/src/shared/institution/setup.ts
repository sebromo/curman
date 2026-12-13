import { useCallback, useEffect, useState } from "react";

import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";

/** Status of one foundational section of the institution, as the backend computes it. */
export type SetupArea = components["schemas"]["SetupArea"];
export type SetupStatus = SetupArea["status"];

export const SETUP_ENDPOINT = "/api/v1/organization/setup-status/";

/** Hub section (URL segment under /institution/) of each foundational area. */
export const SECTION_OF_AREA: Record<string, string> = {
  institution: "profile",
  unit_types: "unit-types",
  units: "structure",
  periods: "periods",
  people: "people",
  committees: "committees",
};

export const INSTITUTION_PATH = "/institution";

export function sectionPath(area: string): string {
  const section = SECTION_OF_AREA[area];
  return section ? `${INSTITUTION_PATH}/${section}` : INSTITUTION_PATH;
}

/** True when a section can be worked on: every section it needs has usable records. Sections
 * the user cannot inspect do not block (the backend still validates every operation). */
export function blockingPrerequisites(area: SetupArea, areas: SetupArea[]): SetupArea[] {
  return area.requires
    .map((code) => areas.find((a) => a.code === code))
    .filter(
      (required): required is SetupArea =>
        required !== undefined &&
        (required.status === "missing" || required.status === "inactive_only"),
    );
}

/** Sections the platform needs that are not yet usable. */
export function pendingMandatory(areas: SetupArea[]): SetupArea[] {
  return areas.filter(
    (a) => a.mandatory && a.status !== "complete" && a.status !== "no_permission",
  );
}

export function useSetupStatus(enabled = true) {
  const [areas, setAreas] = useState<SetupArea[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => setReloads((n) => n + 1), []);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    apiRequest<SetupArea[]>(SETUP_ENDPOINT)
      .then((rows) => {
        if (!cancelled) {
          setAreas(rows);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [enabled, reloads]);

  return { areas, failed, reload };
}
