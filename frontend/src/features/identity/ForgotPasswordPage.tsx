import { Button, TextInput } from "@carbon/react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Notice } from "@/design-system";

import { requestPasswordReset } from "./api";
import { textField, useFormSubmit } from "./forms";

export default function ForgotPasswordPage() {
  const { t } = useTranslation("identity");
  const { error, done, submitting, submit } = useFormSubmit(async (form) => {
    const username = textField(form, "username").trim();
    if (!username) return t("validation.usernameRequired");
    await requestPasswordReset(username);
    return undefined;
  });

  return (
    <section className="cm-auth-panel">
      <h1>{t("forgot.title")}</h1>
      {done ? (
        <Notice kind="success">{t("forgot.sent")}</Notice>
      ) : (
        <form className="cm-form" onSubmit={(event) => void submit(event)} noValidate>
          <p>{t("forgot.help")}</p>
          <TextInput
            id="username"
            name="username"
            labelText={t("login.username")}
            autoComplete="username"
            required
          />
          {error && <Notice>{error}</Notice>}
          <Button type="submit" disabled={submitting}>
            {t("forgot.submit")}
          </Button>
        </form>
      )}
      <p>
        <Link to="/login">{t("forgot.back")}</Link>
      </p>
    </section>
  );
}
