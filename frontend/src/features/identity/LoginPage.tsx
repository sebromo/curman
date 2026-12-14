import { Button, InlineLoading, PasswordInput, TextInput } from "@carbon/react";
import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { Notice } from "@/design-system";
import { ApiError } from "@/shared/api/client";

import { OIDC_ERRORS, getAuthOptions, getIdentityProviders, identityLoginUrl } from "./api";
import type { IdentityProvider } from "./api";
import { useAuth } from "./AuthContext";
import { textField } from "./forms";

interface FieldErrors {
  username?: string;
  password?: string;
}

/** Sign-in methods offered by this installation (public configuration, never per account). */
interface Methods {
  state: "loading" | "ready" | "failed";
  resetEnabled: boolean;
  providers: IdentityProvider[];
}

function useMethods(attempt: number): Methods {
  const [methods, setMethods] = useState<Methods>({
    state: "loading",
    resetEnabled: false,
    providers: [],
  });
  useEffect(() => {
    let cancelled = false;
    // Independent: password recovery stays available when the provider list cannot be loaded.
    void Promise.allSettled([getAuthOptions(), getIdentityProviders()]).then(
      ([options, providers]) => {
        if (cancelled) return;
        setMethods({
          state:
            options.status === "fulfilled" && providers.status === "fulfilled" ? "ready" : "failed",
          resetEnabled: options.status === "fulfilled" && options.value.password_reset_enabled,
          providers: providers.status === "fulfilled" ? providers.value : [],
        });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [attempt]);
  return methods;
}

/**
 * Sign-in, in the authentication panel of the split-screen layout. The identifier and password
 * go together to the existing session login: CurMan has no server-side discovery of each
 * account's sign-in method (which would also have to avoid revealing which accounts exist), so
 * the page does not guess a method from the identifier. Institutional providers, when
 * configured, are offered to everyone as an alternative; the server decides whether the
 * resulting identity may sign in.
 */
export default function LoginPage() {
  const { t } = useTranslation("identity");
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [attempt, setAttempt] = useState(0);
  const methods = useMethods(attempt);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (user) return <Navigate to="/" replace />;

  const oidcError = params.get("oidc_error");

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const username = textField(form, "username").trim();
    const password = textField(form, "password");

    const nextErrors: FieldErrors = {};
    if (!username) nextErrors.username = t("validation.usernameRequired");
    if (!password) nextErrors.password = t("validation.passwordRequired");
    setErrors(nextErrors);
    setServerError(null);
    if (nextErrors.username || nextErrors.password) return;

    setSubmitting(true);
    try {
      await signIn(username, password);
      await navigate("/");
    } catch (error) {
      setServerError(error instanceof ApiError ? error.message : t("login.networkError"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="cm-login__section" aria-labelledby="login-title">
      <p className="cm-login__kicker">{t("login.kicker")}</p>
      <h1 id="login-title">{t("login.welcome")}</h1>
      <p className="cm-login__intro">{t("login.intro")}</p>

      <div className="cm-login__actions">
        {oidcError && (
          <Notice>
            {t(`oidc.errors.${OIDC_ERRORS.includes(oidcError) ? oidcError : "failed"}`)}
          </Notice>
        )}
        <form
          className="cm-login__form"
          onSubmit={(event) => void handleSubmit(event)}
          noValidate
          aria-busy={submitting}
        >
          <TextInput
            id="username"
            name="username"
            size="lg"
            labelText={t("login.username")}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            invalid={Boolean(errors.username)}
            invalidText={errors.username}
          />
          <PasswordInput
            id="password"
            name="password"
            size="lg"
            labelText={t("login.password")}
            autoComplete="current-password"
            showPasswordLabel={t("password.show")}
            hidePasswordLabel={t("password.hide")}
            invalid={Boolean(errors.password)}
            invalidText={errors.password}
          />
          {serverError && <Notice>{serverError}</Notice>}
          <Button type="submit" size="lg" disabled={submitting}>
            {submitting ? <InlineLoading description={t("login.submitting")} /> : t("login.submit")}
          </Button>
        </form>
        {methods.resetEnabled && (
          <p className="cm-login__secondary">
            <Link className="cds--link" to="/forgot-password">
              {t("login.forgot")}
            </Link>
          </p>
        )}

        {methods.state === "loading" && (
          <InlineLoading className="cm-login__status" description={t("login.loadingMethods")} />
        )}
        {methods.state === "failed" && (
          <div className="cm-login__status">
            <Notice kind="warning">{t("login.methodsUnavailable")}</Notice>
            <Button kind="ghost" size="sm" onClick={() => setAttempt((n) => n + 1)}>
              {t("login.retry")}
            </Button>
          </div>
        )}
        {methods.providers.length > 0 && (
          <>
            <p className="cm-login__divider">
              <span>{t("login.or")}</span>
            </p>
            {methods.providers.map((provider) => (
              <Button
                key={provider.code}
                kind="tertiary"
                size="lg"
                href={identityLoginUrl(provider.code)}
              >
                {t("login.withProvider", { provider: provider.name })}
              </Button>
            ))}
          </>
        )}
      </div>
    </section>
  );
}
