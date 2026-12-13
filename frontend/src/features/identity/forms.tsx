import { PasswordInput } from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/shared/api/client";

export function textField(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

interface SubmitState {
  error: string | null;
  done: boolean;
  submitting: boolean;
  submit: (event: SubmitEvent<HTMLFormElement>) => Promise<void>;
  setError: (message: string | null) => void;
}

/** Runs `action` with the form's data and tracks submitting/error/done state. Returning a
 * string from `action` reports it as a validation error instead of completing. */
export function useFormSubmit(
  action: (form: FormData) => Promise<string | undefined>,
): SubmitState {
  const { t } = useTranslation();
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError(null);
    setSubmitting(true);
    try {
      const problem = await action(form);
      if (problem) setError(problem);
      else setDone(true);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.generic"));
    } finally {
      setSubmitting(false);
    }
  }
  return { error, done, submitting, submit, setError };
}

export function PasswordFields({ withCurrent = false }: { withCurrent?: boolean }) {
  const { t } = useTranslation("identity");
  const common = {
    type: "password" as const,
    required: true,
    showPasswordLabel: t("password.show"),
    hidePasswordLabel: t("password.hide"),
  };
  return (
    <>
      {withCurrent && (
        <PasswordInput
          {...common}
          id="current_password"
          name="current_password"
          labelText={t("password.current")}
          autoComplete="current-password"
        />
      )}
      <PasswordInput
        {...common}
        id="new_password"
        name="new_password"
        labelText={t("password.new")}
        autoComplete="new-password"
      />
      <PasswordInput
        {...common}
        id="confirm_password"
        name="confirm_password"
        labelText={t("password.confirm")}
        autoComplete="new-password"
      />
    </>
  );
}

/** Validation message, or undefined if the new password and its confirmation are usable. */
export function checkNewPassword(form: FormData, t: (key: string) => string): string | undefined {
  const next = textField(form, "new_password");
  if (!next) return t("validation.passwordRequired");
  if (next !== textField(form, "confirm_password")) return t("validation.passwordMismatch");
  return undefined;
}
