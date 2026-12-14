import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import type { ReactNode } from "react";

import { useAuth } from "@/features/identity/AuthContext";

import { useAccess } from "./AccessContext";
import type { FeatureDefinition } from "./features";

export default function FeatureGuard({
  feature,
  children,
}: {
  feature: FeatureDefinition;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const { ready: authReady, user } = useAuth();
  const access = useAccess();

  if (!authReady || !access.ready) return <p role="status">{t("status.loading")}</p>;
  if (!user) return <Navigate to="/login" replace />;
  if (
    !access.isModuleEnabled(feature.moduleCode) ||
    (feature.permission !== undefined && !access.can(feature.permission))
  ) {
    return (
      <section className="cm-section" role="alert">
        <h1>{t("access.forbiddenTitle")}</h1>
        <p>{t("access.forbiddenText")}</p>
      </section>
    );
  }
  return <>{children}</>;
}
