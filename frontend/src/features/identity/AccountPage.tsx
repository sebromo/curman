import { Button } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useSearchParams } from "react-router-dom";

import { LoadingState, Notice, PageHeader, Section } from "@/design-system";
import { ApiError } from "@/shared/api/client";

import { OIDC_ERRORS, changePassword, getIdentityProviders, startIdentityLink } from "./api";
import type { IdentityProvider } from "./api";
import { useAuth } from "./AuthContext";
import { PasswordFields, checkNewPassword, textField, useFormSubmit } from "./forms";

/** Your account: password and, when a provider is configured, your institutional identity. */
export default function AccountPage() {
  const { t } = useTranslation("identity");
  const { ready, user } = useAuth();
  const [params] = useSearchParams();
  const [providers, setProviders] = useState<IdentityProvider[]>([]);
  const [linkError, setLinkError] = useState<string | null>(null);
  const { error, done, submitting, submit } = useFormSubmit(async (form) => {
    const problem = checkNewPassword(form, t);
    if (problem) return problem;
    await changePassword(textField(form, "current_password"), textField(form, "new_password"));
    return undefined;
  });

  useEffect(() => {
    let cancelled = false;
    getIdentityProviders()
      .then((list) => {
        if (!cancelled) setProviders(list);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  async function link(provider: IdentityProvider) {
    setLinkError(null);
    try {
      window.location.assign((await startIdentityLink(provider.code)).redirect_url);
    } catch (caught) {
      setLinkError(caught instanceof ApiError ? caught.message : t("oidc.errors.failed"));
    }
  }

  if (!ready) return <LoadingState />;
  if (!user) return <Navigate to="/login" replace />;

  const linked = providers.find((p) => p.code === params.get("oidc_linked"));
  const oidcError = params.get("oidc_error");

  return (
    <>
      <PageHeader
        title={t("account.title")}
        description={t("session.signedInAs", { username: user.username })}
      />
      <Section title={t("password.changeTitle")}>
        {done ? (
          <Notice kind="success">{t("password.changed")}</Notice>
        ) : (
          <form className="cm-form" onSubmit={(event) => void submit(event)} noValidate>
            <PasswordFields withCurrent />
            {error && <Notice>{error}</Notice>}
            <Button type="submit" disabled={submitting}>
              {t("password.submit")}
            </Button>
          </form>
        )}
      </Section>
      {providers.length > 0 && (
        <Section title={t("oidc.accountTitle")}>
          {linked && <Notice kind="success">{t("oidc.linked", { provider: linked.name })}</Notice>}
          {oidcError && (
            <Notice>
              {t(`oidc.errors.${OIDC_ERRORS.includes(oidcError) ? oidcError : "failed"}`)}
            </Notice>
          )}
          {linkError && <Notice>{linkError}</Notice>}
          <div className="cm-form">
            {providers.map((provider) => (
              <Button key={provider.code} kind="tertiary" onClick={() => void link(provider)}>
                {t("oidc.link", { provider: provider.name })}
              </Button>
            ))}
          </div>
        </Section>
      )}
    </>
  );
}
