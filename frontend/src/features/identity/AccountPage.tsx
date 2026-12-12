import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";

import { changePassword } from "./api";
import { useAuth } from "./AuthContext";
import { PasswordFields, checkNewPassword, textField, useFormSubmit } from "./forms";

export default function AccountPage() {
  const { t } = useTranslation("identity");
  const { ready, user } = useAuth();
  const { error, done, submitting, submit } = useFormSubmit(async (form) => {
    const problem = checkNewPassword(form, t);
    if (problem) return problem;
    await changePassword(textField(form, "current_password"), textField(form, "new_password"));
    return undefined;
  });

  if (!ready) return <p role="status">{t("common:status.loading")}</p>;
  if (!user) return <Navigate to="/login" replace />;

  return (
    <section className="card narrow">
      <h1>{t("account.title")}</h1>
      <p>{t("session.signedInAs", { username: user.username })}</p>
      <h2>{t("password.changeTitle")}</h2>
      {done ? (
        <p role="status">{t("password.changed")}</p>
      ) : (
        <form onSubmit={(event) => void submit(event)} noValidate>
          <PasswordFields withCurrent />
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="submit" disabled={submitting}>
            {t("password.submit")}
          </button>
        </form>
      )}
    </section>
  );
}
