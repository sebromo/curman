import { Button } from "@carbon/react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";

import { changePassword } from "./api";
import { LoadingState, Notice, PageHeader, Section } from "@/design-system";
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

  if (!ready) return <LoadingState />;
  if (!user) return <Navigate to="/login" replace />;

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
    </>
  );
}
