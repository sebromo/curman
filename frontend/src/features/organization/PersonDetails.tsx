import { Modal } from "@carbon/react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { LoadingState, Notice, StatusTag } from "@/design-system";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";
import { AccountStatusTag, accountOf } from "@/shared/identity/accounts";
import { PERSON_TYPES } from "@/shared/institution/relations";

type Account = components["schemas"]["Account"];

interface Props {
  person: Row;
  positions: string[];
  onClose: () => void;
}

/** A person's record and, for account administrators, the account that belongs to them. */
export default function PersonDetails({ person, positions, onClose }: Props) {
  const { t } = useTranslation("organization");
  const { can } = useAccess();
  const format = useFormatters();
  const summary = accountOf(person);
  const account = useApiData<Account>(
    summary && can("identity.view_user") ? `/api/v1/users/${summary.id}/` : null,
    t("loadFailed"),
  );
  const type = display(person.person_type);
  const when = (value: string | null | undefined) => (value ? format.dateTime(value) : "—");

  return (
    <Modal
      open
      passiveModal
      modalHeading={display(person.full_name)}
      closeButtonLabel={t("people.details.close")}
      onRequestClose={onClose}
    >
      <dl className="cm-facts">
        <dt>{t("columns.email")}</dt>
        <dd>
          {display(person.email)}{" "}
          {person.email_verified === true ? (
            <StatusTag status="verified" label={t("people.details.verified")} />
          ) : (
            <StatusTag status="unverified" label={t("people.details.unverified")} />
          )}
        </dd>
        <dt>{t("columns.personType")}</dt>
        <dd>{PERSON_TYPES.includes(type) ? t(`enums.personType.${type}`) : type}</dd>
        <dt>{t("columns.institutionalCode")}</dt>
        <dd>{display(person.institutional_code) || "—"}</dd>
        <dt>{t("columns.personStatus")}</dt>
        <dd>
          {person.is_active === true
            ? t("people.personStatus.active")
            : t("people.personStatus.inactive")}
        </dd>
        <dt>{t("columns.positions")}</dt>
        <dd>{positions.length > 0 ? positions.join("; ") : "—"}</dd>
      </dl>

      {summary && (
        <>
          <h3 className="cm-facts__heading">{t("people.details.account")}</h3>
          {account.loading && <LoadingState />}
          {account.error && <Notice>{account.error}</Notice>}
          {account.data && (
            <dl className="cm-facts">
              <dt>{t("columns.username")}</dt>
              <dd>{account.data.username}</dd>
              <dt>{t("columns.account")}</dt>
              <dd>
                <AccountStatusTag status={account.data.status} />
              </dd>
              <dt>{t("people.details.lastLogin")}</dt>
              <dd>{when(account.data.last_login)}</dd>
              {account.data.activation && account.data.status === "pending" && (
                <>
                  <dt>{t("people.details.activation")}</dt>
                  <dd>
                    {t(`people.details.delivery.${account.data.activation.delivery_status}`)}
                    {" · "}
                    {t("people.details.expires", {
                      date: when(account.data.activation.expires_at),
                    })}
                  </dd>
                </>
              )}
              <dt>{t("people.details.identities")}</dt>
              <dd>
                {account.data.identities.length === 0
                  ? "—"
                  : account.data.identities
                      .map((identity) =>
                        identity.status === "revoked"
                          ? `${identity.provider} (${t("people.details.revoked")})`
                          : identity.provider,
                      )
                      .join(", ")}
              </dd>
              <dt>{t("people.details.roles")}</dt>
              <dd>
                {account.data.roles.length === 0
                  ? "—"
                  : account.data.roles
                      .map((role) =>
                        role.scope_unit ? `${role.role} — ${role.scope_unit}` : role.role,
                      )
                      .join("; ")}
              </dd>
            </dl>
          )}
        </>
      )}
    </Modal>
  );
}
