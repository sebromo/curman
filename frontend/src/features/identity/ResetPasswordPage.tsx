import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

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
      <section className="card narrow">
        <h1>{t("reset.title")}</h1>
        <p className="error" role="alert">
          {t("reset.invalidLink")}
        </p>
        <Link to="/forgot-password">{t("reset.requestAgain")}</Link>
      </section>
    );
  }

  return (
    <section className="card narrow">
      <h1>{t("reset.title")}</h1>
      {done ? (
        <p role="status">
          {t("reset.done")} <Link to="/login">{t("login.submit")}</Link>
        </p>
      ) : (
        <form onSubmit={(event) => void submit(event)} noValidate>
          <PasswordFields />
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={submitting}>
            {t("reset.submit")}
          </button>
        </form>
      )}
    </section>
  );
}
