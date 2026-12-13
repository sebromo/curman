import { Button } from "@carbon/react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import { Notice } from "@/design-system";

import { confirmPasswordReset } from "./api";
import { PasswordFields, checkNewPassword, textField, useFormSubmit } from "./forms";

export default function ResetPasswordPage() {
  const { t } = useTranslation("identity");
  const [params] = useSearchParams();
  const uid = params.get("uid") ?? "";
  const token = params.get("token") ?? "";
  const { error, done, submitting, submit } = useFormSubmit(async (form) => {
    const problem = checkNewPassword(form, t);
    if (problem) return problem;
    await confirmPasswordReset(uid, token, textField(form, "new_password"));
    return undefined;
  });

  if (!uid || !token) {
    return (
      <section className="cm-auth-panel">
        <h1>{t("reset.title")}</h1>
        <Notice>{t("reset.invalidLink")}</Notice>
        <Link to="/forgot-password">{t("reset.requestAgain")}</Link>
      </section>
    );
  }

  return (
    <section className="cm-auth-panel">
      <h1>{t("reset.title")}</h1>
      {done ? (
        <>
          <Notice kind="success">{t("reset.done")}</Notice>
          <Link to="/login">{t("login.submit")}</Link>
        </>
      ) : (
        <form className="cm-form" onSubmit={(event) => void submit(event)} noValidate>
          <PasswordFields />
          {error && <Notice>{error}</Notice>}
          <Button type="submit" disabled={submitting}>
            {t("reset.submit")}
          </Button>
        </form>
      )}
    </section>
  );
}
