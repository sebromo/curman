import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { Button, PasswordInput, TextInput } from "@carbon/react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate } from "react-router-dom";

import { Notice } from "@/design-system";
import { ApiError } from "@/shared/api/client";

import { getAuthOptions } from "./api";
import { useAuth } from "./AuthContext";

interface FieldErrors {
  username?: string;
  password?: string;
}

function textField(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

export default function LoginPage() {
  const { t } = useTranslation("identity");
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [errors, setErrors] = useState<FieldErrors>({});
  const [serverError, setServerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [resetEnabled, setResetEnabled] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getAuthOptions()
      .then((options) => {
        if (!cancelled) setResetEnabled(options.password_reset_enabled);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  if (user) return <Navigate to="/" replace />;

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
      setServerError(error instanceof ApiError ? error.message : null);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="cm-auth-panel">
      <h1>{t("login.title")}</h1>
      <form className="cm-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
        <TextInput
          id="username"
          name="username"
          labelText={t("login.username")}
          autoComplete="username"
          invalid={Boolean(errors.username)}
          invalidText={errors.username}
          aria-describedby={errors.username ? "username-error-msg" : undefined}
        />
        <PasswordInput
          id="password"
          name="password"
          labelText={t("login.password")}
          autoComplete="current-password"
          showPasswordLabel={t("password.show")}
          hidePasswordLabel={t("password.hide")}
          invalid={Boolean(errors.password)}
          invalidText={errors.password}
          aria-describedby={errors.password ? "password-error-msg" : undefined}
        />
        {serverError && <Notice>{serverError}</Notice>}
        <Button type="submit" disabled={submitting}>
          {submitting ? t("login.submitting") : t("login.submit")}
        </Button>
      </form>
      {resetEnabled && (
        <p>
          <Link to="/forgot-password">{t("login.forgot")}</Link>
        </p>
      )}
    </section>
  );
}
