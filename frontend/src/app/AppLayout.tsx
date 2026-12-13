import {
  Book,
  Certificate,
  Enterprise,
  Home,
  Logout,
  Rule,
  Settings,
  UserAvatar,
} from "@carbon/icons-react";
import type { ComponentType } from "react";
import {
  Header,
  HeaderGlobalAction,
  HeaderGlobalBar,
  HeaderMenuButton,
  HeaderName,
  SideNav,
  SideNavItems,
  SideNavLink,
  SideNavMenu,
  SideNavMenuItem,
  Theme,
} from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { applyInstitutionColor } from "@/design-system/branding";
import { useAuth } from "@/features/identity/AuthContext";
import { LOGO_ENDPOINT, getInstitution } from "@/shared/institution/api";
import type { InstitutionProfile } from "@/shared/institution/api";

import { useAccess } from "./AccessContext";
import { FEATURES, NAV_GROUPS } from "./features";
import type { FeatureDefinition, NavGroup } from "./features";

const GROUP_ICONS: Record<NavGroup, ComponentType> = {
  institution: Enterprise,
  quality: Certificate,
  academic: Book,
  reference: Rule,
  administration: Settings,
};
import NotificationBell from "@/features/notifications/NotificationBell";

import LanguageSwitcher from "./LanguageSwitcher";

/**
 * Application shell (Carbon UI Shell): dark header with identity, language and session actions;
 * side navigation grouped by area, showing only enabled modules the user may open (the backend
 * enforces the same rules). Below the `lg` breakpoint the side navigation becomes a menu.
 */
/** True on the feature's own page and its sub-routes; "/quality" does not match "/quality-work". */
function isWithin(pathname: string, path: string): boolean {
  return pathname === `/${path}` || pathname.startsWith(`/${path}/`);
}

export default function AppLayout() {
  const { t } = useTranslation();
  const { ready, user, signOut } = useAuth();
  const access = useAccess();
  const navigate = useNavigate();
  const location = useLocation();
  const [institution, setInstitution] = useState<InstitutionProfile | null>(null);
  // The mobile menu stays open only on the page where it was opened, so navigating closes it.
  const [navOpenAt, setNavOpenAt] = useState<string | null>(null);
  const navOpen = navOpenAt === location.pathname;
  const setNavOpen = (open: boolean) => setNavOpenAt(open ? location.pathname : null);

  // Institutional branding is configuration data; the bundled texts are only the fallback.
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

  const visible: FeatureDefinition[] =
    user && access.ready
      ? FEATURES.filter(
          (feature) =>
            !feature.hidden &&
            access.isModuleEnabled(feature.moduleCode) &&
            (feature.permission === undefined || access.can(feature.permission)),
        )
      : [];
  const showNav = Boolean(user);

  return (
    <>
      <a className="cm-skip-link" href="#content">
        {t("nav.skipToContent")}
      </a>
      <Theme theme="g100">
        <Header aria-label={t("app.name")}>
          {showNav && (
            <HeaderMenuButton
              aria-label={navOpen ? t("nav.closeMenu") : t("nav.openMenu")}
              isActive={navOpen}
              aria-expanded={navOpen}
              onClick={() => setNavOpen(!navOpen)}
            />
          )}
          <HeaderName as={Link} to="/" prefix="">
            {institution?.has_logo && (
              <img className="cm-header__logo" src={LOGO_ENDPOINT} alt="" />
            )}
            {t("app.name")}
            <span className="cm-header__institution">
              {institution?.name ?? t("app.institution")}
            </span>
          </HeaderName>
          <HeaderGlobalBar>
            <div className="cm-header__language">
              <LanguageSwitcher />
            </div>
            {ready &&
              (user ? (
                <>
                  {access.isModuleEnabled("notifications") && <NotificationBell />}
                  <HeaderGlobalAction
                    aria-label={t("nav.account")}
                    tooltipAlignment="end"
                    isActive={location.pathname === "/account"}
                    onClick={() => void navigate("/account")}
                  >
                    <UserAvatar size={20} />
                  </HeaderGlobalAction>
                  <HeaderGlobalAction
                    aria-label={t("nav.logout")}
                    tooltipAlignment="end"
                    onClick={() => void signOut()}
                  >
                    <Logout size={20} />
                  </HeaderGlobalAction>
                </>
              ) : (
                <Link className="cm-header__login" to="/login">
                  {t("nav.login")}
                </Link>
              ))}
          </HeaderGlobalBar>
        </Header>
      </Theme>
      {showNav && (
        <SideNav
          aria-label={t("nav.main")}
          expanded={navOpen}
          isPersistent
          onOverlayClick={() => setNavOpen(false)}
          onSideNavBlur={() => setNavOpen(false)}
        >
          <SideNavItems>
            <SideNavLink
              as={NavLink}
              to="/"
              end
              renderIcon={Home}
              isActive={location.pathname === "/"}
            >
              {t("nav.home")}
            </SideNavLink>
            {NAV_GROUPS.map((group) => {
              const items = visible.filter((feature) => feature.group === group);
              if (items.length === 0) return null;
              const active = items.some((f) => isWithin(location.pathname, f.path));
              return (
                <SideNavMenu
                  key={group}
                  title={t(`nav.groups.${group}`)}
                  renderIcon={GROUP_ICONS[group]}
                  defaultExpanded
                  isActive={active}
                >
                  {items.map((feature) => (
                    <SideNavMenuItem
                      key={feature.path}
                      as={NavLink}
                      to={`/${feature.path}`}
                      isActive={isWithin(location.pathname, feature.path)}
                    >
                      {t(feature.labelKey)}
                    </SideNavMenuItem>
                  ))}
                </SideNavMenu>
              );
            })}
          </SideNavItems>
        </SideNav>
      )}
      <main id="content" className={`cm-content${showNav ? "" : " cm-content--no-nav"}`}>
        <div className="cm-content__inner">
          <Outlet />
        </div>
      </main>
    </>
  );
}
