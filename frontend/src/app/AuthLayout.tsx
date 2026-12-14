import { Education } from "@carbon/icons-react";
import { Layer } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Outlet } from "react-router-dom";

import { applyInstitutionColor } from "@/design-system/branding";
import { LOGO_ENDPOINT, getInstitution } from "@/shared/institution/api";
import type { InstitutionProfile } from "@/shared/institution/api";

import LanguageSwitcher from "./LanguageSwitcher";

/** The product's wordmark: the fallback logo, and the brand of the visual panel. */
function Wordmark({ inverse = false }: { inverse?: boolean }) {
  const { t } = useTranslation();
  return (
    <span className={`cm-login__wordmark${inverse ? " cm-login__wordmark--inverse" : ""}`}>
      <Education size={32} aria-hidden="true" />
      {t("app.name")}
    </span>
  );
}

/**
 * The institution's logo when one is configured, otherwise the CurMan wordmark. A logo that fails
 * to load falls back to the wordmark too.
 */
function BrandMark({ institution }: { institution: InstitutionProfile | null }) {
  const [failed, setFailed] = useState(false);
  if (institution?.has_logo && !failed) {
    return (
      <img
        className="cm-login__logo"
        src={LOGO_ENDPOINT}
        alt={institution.name}
        onError={() => setFailed(true)}
      />
    );
  }
  return <Wordmark />;
}

/**
 * Split-screen layout of the unauthenticated pages (sign-in, password recovery, account
 * activation, e-mail verification), after Carbon's split-screen login pattern: the
 * authentication panel holds every action; the visual panel only presents the product. The
 * authentication panel comes first in the document, so keyboard and screen-reader users reach
 * the form first; on wide screens it is shown on the right.
 */
export default function AuthLayout() {
  const { t } = useTranslation("identity");
  const [institution, setInstitution] = useState<InstitutionProfile | null>(null);

  // Institutional branding is configuration data; the product texts are the fallback.
  useEffect(() => {
    let cancelled = false;
    getInstitution()
      .then((profile) => {
        if (cancelled || !profile) return;
        setInstitution(profile);
        applyInstitutionColor(profile.primary_color);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="cm-login">
      <main className="cm-login__panel" id="content">
        <div className="cm-login__toolbar">
          <LanguageSwitcher />
        </div>
        <Layer className="cm-login__content">
          <div
            className={`cm-login__brand-mark${institution?.has_logo ? "" : " cm-login__brand-mark--fallback"}`}
          >
            <BrandMark institution={institution} />
          </div>
          <Outlet />
        </Layer>
      </main>
      <aside className="cm-login__visual" aria-label={t("brand.label")}>
        <div className="cm-login__visual-brand">
          <Wordmark inverse />
          <span className="cm-login__descriptor">{t("brand.descriptor")}</span>
        </div>
        <div className="cm-login__visual-copy">
          <span>{t("brand.eyebrow")}</span>
          <h2>{t("brand.headline")}</h2>
          <p>{t("brand.copy")}</p>
        </div>
        <small>{institution?.name ?? t("brand.footer")}</small>
      </aside>
    </div>
  );
}
