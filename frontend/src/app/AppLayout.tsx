import { useTranslation } from "react-i18next";
import { Link, Outlet } from "react-router-dom";

import { useAuth } from "@/features/identity/AuthContext";

import LanguageSwitcher from "./LanguageSwitcher";

export default function AppLayout() {
  const { t } = useTranslation();
  const { ready, user, signOut } = useAuth();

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
          {ready &&
            (user ? (
              <button type="button" className="link" onClick={() => void signOut()}>
                {t("nav.logout")}
              </button>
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
