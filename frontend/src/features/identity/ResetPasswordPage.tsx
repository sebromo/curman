import { Button } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { Notice } from "@/design-system";
import { ApiError } from "@/shared/api/client";

import {
  acceptInvitation,
  confirmPasswordReset,
  getIdentityProviders,
  linkParameters,
  startIdentityActivation,
} from "./api";
import type { IdentityProvider } from "./api";
import { PasswordFields, checkNewPassword, textField, useFormSubmit } from "./forms";

/**
 * Reads the e-mailed link once and removes it from the address bar, so the token is neither
 * kept in the browser history nor shown on screen. Links carry their values in the fragment
 * (`#token=…`), which browsers never send to the server.
 */
export function useLinkParameters(): URLSearchParams {
  const location = useLocation();
  const navigate = useNavigate();
  const [params] = useState(() => linkParameters(location.hash));
  useEffect(() => {
    if (location.hash) void navigate(location.pathname, { replace: true });
  }, [location.hash, location.pathname, navigate]);
  return params;
}

/**
 * Choosing a password from an e-mailed link: a password reset, or (`invitation`) the activation
 * of an account an administrator opened for the person. An invitation can instead be completed
 * with the institutional identity provider, when one is configured.
 */
export default function ResetPasswordPage({ invitation = false }: { invitation?: boolean }) {
  const { t } = useTranslation("identity");
  const params = useLinkParameters();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const texts = invitation ? "invitation" : "reset";
  const [providers, setProviders] = useState<IdentityProvider[]>([]);
  const [providerError, setProviderError] = useState<string | null>(null);
  const { error, done, submitting, submit } = useFormSubmit(async (form) => {
    const problem = checkNewPassword(form, t);
    if (problem) return problem;
    const password = textField(form, "new_password");
    await (invitation
      ? acceptInvitation(token, password)
      : confirmPasswordReset(uid, token, password));
    return undefined;
  });

  useEffect(() => {
    if (!invitation) return;
    let cancelled = false;
    getIdentityProviders()
      .then((list) => {
        if (!cancelled) setProviders(list);
      })
      .catch(() => undefined); // without providers the password form is enough
    return () => {
      cancelled = true;
    };
  }, [invitation]);

  async function activateWith(provider: IdentityProvider) {
    setProviderError(null);
    try {
      window.location.assign((await startIdentityActivation(provider.code, token)).redirect_url);
    } catch (caught) {
      setProviderError(caught instanceof ApiError ? caught.message : t("invitation.invalidLink"));
    }
  }

  if (!token || (!invitation && !uid)) {
    return (
      <section className="cm-auth-panel">
        <h1>{t(`${texts}.title`)}</h1>
        <Notice>{t(`${texts}.invalidLink`)}</Notice>
        {!invitation && <Link to="/forgot-password">{t("reset.requestAgain")}</Link>}
      </section>
    );
  }

  return (
    <section className="cm-auth-panel">
      <h1>{t(`${texts}.title`)}</h1>
      {done ? (
        <>
          <Notice kind="success">{t(`${texts}.done`)}</Notice>
          <Link to="/login">{t("login.submit")}</Link>
        </>
      ) : (
        <>
          <form className="cm-form" onSubmit={(event) => void submit(event)} noValidate>
            <PasswordFields />
            {error && <Notice>{error}</Notice>}
            <Button type="submit" disabled={submitting}>
              {t(`${texts}.submit`)}
            </Button>
          </form>
          {providers.length > 0 && (
            <div className="cm-form">
              <p>{t("invitation.orProvider")}</p>
              {providers.map((provider) => (
                <Button
                  key={provider.code}
                  kind="tertiary"
                  onClick={() => void activateWith(provider)}
                >
                  {t("invitation.withProvider", { provider: provider.name })}
                </Button>
              ))}
              {providerError && <Notice>{providerError}</Notice>}
            </div>
          )}
        </>
      )}
    </section>
  );
}
