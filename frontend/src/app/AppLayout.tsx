import { useTranslation } from "react-i18next";
import { Link, Outlet } from "react-router-dom";

import { useAuth } from "@/features/identity/AuthContext";

import { useAccess } from "./AccessContext";
import { FEATURES } from "./features";
import LanguageSwitcher from "./LanguageSwitcher";

export default function AppLayout() {
  const { t } = useTranslation();
  const { ready, user, signOut } = useAuth();
  const access = useAccess();

  return (
    <>
      <a className="skip-link" href="#content">
        {t("nav.skipToContent")}
      </a>
      <header className="app-header">
        <div className="brand">
          <strong>{t("app.name")}</strong>
          <span>{t("app.institution")}</span>
        </div>
        <nav aria-label={t("nav.main")}>
          <Link to="/">{t("nav.home")}</Link>
          {user &&
            access.ready &&
            FEATURES.filter(
              (feature) =>
                access.isModuleEnabled(feature.moduleCode) && access.can(feature.permission),
            ).map((feature) => (
              <Link key={feature.path} to={`/${feature.path}`}>
                {t(feature.labelKey)}
              </Link>
            ))}
          {ready &&
            (user ? (
              <>
                <Link to="/account">{t("nav.account")}</Link>
                <button type="button" className="link" onClick={() => void signOut()}>
                  {t("nav.logout")}
                </button>
              </>
            ) : (
              <Link to="/login">{t("nav.login")}</Link>
            ))}
        </nav>
        <LanguageSwitcher />
      </header>
      <main id="content">
        <Outlet />
      </main>
    </>
  );
}
