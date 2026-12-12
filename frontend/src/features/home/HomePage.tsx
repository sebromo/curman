import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useAuth } from "@/features/identity/AuthContext";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";

type HealthStatus = components["schemas"]["HealthStatus"];
type ServiceState = "checking" | "ready" | "unavailable";

// Fixed sample values: they exist to show locale-aware formatting, not real data.
const SAMPLE_DATE = "2026-03-05T15:30:00Z";
const SAMPLE_NUMBER = 1234567.89;
const SAMPLE_FRACTION = 0.857;
const SAMPLE_AMOUNT = 2500000;
const SAMPLE_COUNT = 1;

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

export default function HomePage() {
  const { t } = useTranslation("home");
  const { t: tIdentity } = useTranslation("identity");
  const { user } = useAuth();
  const format = useFormatters();
  const service = useServiceState();
  const displayName = user ? user.first_name || user.username : "";

  return (
    <>
      <section className="card">
        <h1>{t("title")}</h1>
        <p>{t("welcome")}</p>
        {user ? (
          <p>{tIdentity("session.greeting", { name: displayName })}</p>
        ) : (
          <p>
            <Link to="/login">{t("loginPrompt")}</Link>
          </p>
        )}
      </section>

      <section className="card" aria-labelledby="system-title">
        <h2 id="system-title">{t("system.title")}</h2>
        <p role="status" className={`status status-${service}`}>
          {t(`system.${service}`)}
        </p>
      </section>

      <section className="card" aria-labelledby="formatting-title">
        <h2 id="formatting-title">{t("formatting.title")}</h2>
        <p>{t("formatting.description")}</p>
        <dl className="facts">
          <dt>{t("formatting.date")}</dt>
          <dd>{format.date(SAMPLE_DATE)}</dd>
          <dt>{t("formatting.dateTime")}</dt>
          <dd>{format.dateTime(SAMPLE_DATE)}</dd>
          <dt>{t("formatting.number")}</dt>
          <dd>{format.number(SAMPLE_NUMBER, { maximumFractionDigits: 2 })}</dd>
          <dt>{t("formatting.percent")}</dt>
          <dd>{format.percent(SAMPLE_FRACTION)}</dd>
          <dt>{t("formatting.currency")}</dt>
          <dd>{format.currency(SAMPLE_AMOUNT)}</dd>
          <dt>{t("formatting.plural")}</dt>
          <dd>{t("formatting.peopleCount", { count: SAMPLE_COUNT })}</dd>
          <dd>{t("formatting.peopleCount", { count: SAMPLE_COUNT + 2 })}</dd>
        </dl>
      </section>
    </>
  );
}
