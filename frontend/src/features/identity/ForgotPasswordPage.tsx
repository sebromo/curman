import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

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
    <section className="card narrow">
      <h1>{t("forgot.title")}</h1>
      {done ? (
        <p role="status">{t("forgot.sent")}</p>
      ) : (
        <form onSubmit={(event) => void submit(event)} noValidate>
          <p>{t("forgot.help")}</p>
          <div className="field">
            <label htmlFor="username">{t("login.username")}</label>
            <input id="username" name="username" autoComplete="username" required />
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={submitting}>
            {t("forgot.submit")}
          </button>
        </form>
      )}
      <p>
        <Link to="/login">{t("forgot.back")}</Link>
      </p>
    </section>
  );
}
