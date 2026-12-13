import { ArrowRight } from "@carbon/icons-react";
import { Button, ProgressBar } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useAccess } from "@/app/AccessContext";
import { KpiTile, Notice, PageHeader, Section } from "@/design-system";
import { useAuth } from "@/features/identity/AuthContext";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";
import {
  blockingPrerequisites,
  pendingMandatory,
  sectionPath,
  useSetupStatus,
} from "@/shared/institution/setup";

type HealthStatus = components["schemas"]["HealthStatus"];
type ServiceState = "checking" | "ready" | "unavailable";

/**
 * Each tile answers one question with a count from an existing, scoped list endpoint: the API
 * returns only records in the user's organizational scope, so the figure is what the user may
 * see. A tile is requested only when its module is enabled and the user may view it.
 */
interface TileDefinition {
  id: string;
  moduleCode: string;
  permission: string;
  /** Scoped list endpoint whose `count` is the figure (limit=1 keeps the response small). */
  endpoint: string;
  /** Alternative: a summary endpoint and the numeric field to read. */
  field?: string;
  to: string;
  attention?: boolean;
}

const TILES: TileDefinition[] = [
  {
    id: "processes",
    moduleCode: "quality_processes",
    permission: "quality_processes.view_qualityprocess",
    endpoint: "/api/v1/quality/processes/?limit=1",
    to: "/quality",
  },
  {
    id: "evidencePending",
    moduleCode: "evidence",
    permission: "evidence.view_evidenceitem",
    endpoint: "/api/v1/evidence/versions/?verification_status=unverified&limit=1",
    to: "/evidence",
    attention: true,
  },
  {
    id: "actionsOverdue",
    moduleCode: "improvement_plans",
    permission: "improvement_plans.view_improvementaction",
    endpoint: "/api/v1/improvement-plans/actions/summary/",
    field: "overdue",
    to: "/improvement-plans",
    attention: true,
  },
  {
    id: "regulatoryPending",
    moduleCode: "regulatory_framework",
    permission: "regulatory_framework.view_regulatoryinstrument",
    endpoint: "/api/v1/regulatory/instruments/?verification_status=pending_validation&limit=1",
    to: "/regulatory",
    attention: true,
  },
  {
    id: "indicators",
    moduleCode: "indicators",
    permission: "indicators.view_indicatordefinition",
    endpoint: "/api/v1/indicators/definitions/?status=published&is_current=true&limit=1",
    to: "/indicators",
  },
];

function useServiceState(): ServiceState {
  const [state, setState] = useState<ServiceState>("checking");
  useEffect(() => {
    let cancelled = false;
    apiRequest<HealthStatus>("/api/health/ready/")
      .then(() => {
        if (!cancelled) setState("ready");
      })
      .catch(() => {
        if (!cancelled) setState("unavailable");
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}

type Figures = Record<string, number | "error">;

function useFigures(tiles: TileDefinition[]): Figures {
  const [figures, setFigures] = useState<Figures>({});
  const key = tiles.map((tile) => tile.id).join(",");
  useEffect(() => {
    let cancelled = false;
    for (const tile of tiles) {
      apiRequest<Record<string, unknown>>(tile.endpoint)
        .then((body) => {
          const value = body[tile.field ?? "count"];
          if (!cancelled) {
            setFigures((current) => ({
              ...current,
              [tile.id]: typeof value === "number" ? value : "error",
            }));
          }
        })
        .catch(() => {
          if (!cancelled) setFigures((current) => ({ ...current, [tile.id]: "error" }));
        });
    }
    return () => {
      cancelled = true;
    };
    // `key` identifies the tile set; the array itself is rebuilt on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return figures;
}

/**
 * Progress of the institution's essential configuration, for those who can complete it. It
 * disappears once the essential sections are ready.
 */
function InstitutionSetupCard() {
  const { t } = useTranslation("home");
  const { t: tOrg } = useTranslation("organization");
  const { areas } = useSetupStatus();
  if (!areas) return null;
  const pending = pendingMandatory(areas);
  const next = pending.find((a) => a.can_add && blockingPrerequisites(a, areas).length === 0);
  if (!next) return null;
  const mandatory = areas.filter((a) => a.mandatory && a.status !== "no_permission");
  const done = mandatory.length - pending.length;
  return (
    <Section title={t("setup.title")} description={t("setup.description")}>
      <div className="cm-setup">
        <div className="cm-setup__progress">
          <ProgressBar
            label={tOrg("hub.progress", { done, total: mandatory.length })}
            value={done}
            max={mandatory.length}
          />
        </div>
        <div className="cm-actions">
          <Button as={Link} to={sectionPath(next.code)} renderIcon={ArrowRight}>
            {tOrg("hub.continueWith", { section: tOrg(`hub.areas.${next.code}.title`) })}
          </Button>
          <Button as={Link} to="/institution" kind="ghost">
            {t("setup.overview")}
          </Button>
        </div>
      </div>
    </Section>
  );
}

export default function HomePage() {
  const { t } = useTranslation("home");
  const { t: tIdentity } = useTranslation("identity");
  const { user } = useAuth();
  const access = useAccess();
  const format = useFormatters();
  const service = useServiceState();
  const displayName = user ? user.first_name || user.username : "";
  const tiles =
    user && access.ready
      ? TILES.filter(
          (tile) => access.isModuleEnabled(tile.moduleCode) && access.can(tile.permission),
        )
      : [];
  const figures = useFigures(tiles);

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("welcome")}
        breadcrumbs={[]}
        actions={
          user ? undefined : (
            <Button as={Link} to="/login">
              {t("loginPrompt")}
            </Button>
          )
        }
      />
      {user && <p>{tIdentity("session.greeting", { name: displayName })}</p>}

      {user && access.ready && access.can("organization.view_organizationalunit") && (
        <InstitutionSetupCard />
      )}

      {tiles.length > 0 && (
        <Section title={t("work.title")} description={t("work.description")}>
          <div className="cm-kpi-grid">
            {tiles.map((tile) => {
              const value = figures[tile.id];
              return (
                <KpiTile
                  key={tile.id}
                  label={t(`work.${tile.id}.label`)}
                  value={
                    value === undefined
                      ? "…"
                      : value === "error"
                        ? t("work.unavailable")
                        : format.number(value)
                  }
                  detail={t(`work.${tile.id}.detail`)}
                  to={tile.to}
                  attention={Boolean(tile.attention) && typeof value === "number" && value > 0}
                />
              );
            })}
          </div>
        </Section>
      )}

      <Section title={t("system.title")}>
        {service === "checking" ? (
          <p role="status">{t("system.checking")}</p>
        ) : (
          <Notice kind={service === "ready" ? "success" : "error"}>{t(`system.${service}`)}</Notice>
        )}
      </Section>
    </>
  );
}
