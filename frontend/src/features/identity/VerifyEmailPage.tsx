import { Button } from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { Notice } from "@/design-system";
import { ApiError } from "@/shared/api/client";

import { verifyEmail } from "./api";
import { useLinkParameters } from "./ResetPasswordPage";

/**
 * Confirms a person's new e-mail address from the e-mailed link. It asks for a click rather
 * than confirming on load, so that mail scanners opening the link do not consume it.
 */
export default function VerifyEmailPage() {
  const { t } = useTranslation("identity");
  const token = useLinkParameters().get("token") ?? "";
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setState("busy");
    setError(null);
    try {
      await verifyEmail(token);
      setState("done");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("verifyEmail.invalidLink"));
      setState("idle");
    }
  }

  return (
    <section className="cm-auth-panel">
      <h1>{t("verifyEmail.title")}</h1>
      {!token ? (
        <Notice>{t("verifyEmail.invalidLink")}</Notice>
      ) : state === "done" ? (
        <>
          <Notice kind="success">{t("verifyEmail.done")}</Notice>
          <Link to="/">{t("verifyEmail.continue")}</Link>
        </>
      ) : (
        <div className="cm-form">
          <p>{t("verifyEmail.intro")}</p>
          {error && <Notice>{error}</Notice>}
          <Button disabled={state === "busy"} onClick={() => void confirm()}>
            {t("verifyEmail.submit")}
          </Button>
        </div>
      )}
    </section>
  );
}
