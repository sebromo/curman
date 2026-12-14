import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { Notice, StatusTag } from "@/design-system";
import type { StatusTone } from "@/design-system";
import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { display } from "@/shared/components/ResourceList";
import type { Row, RowAction } from "@/shared/components/ResourceList";

export type AccountStatus = components["schemas"]["AccountStatusEnum"];
export type DeliveryStatus = components["schemas"]["DeliveryStatusEnum"];

const STATUSES: readonly string[] = [
  "pending",
  "active",
  "suspended",
  "deactivated",
] satisfies AccountStatus[];
const DELIVERY: readonly DeliveryStatus[] = [
  "sent",
  "failed",
  "not_configured",
  "manual",
] satisfies DeliveryStatus[];

const TONE: Record<AccountStatus, StatusTone> = {
  pending: "warning",
  active: "success",
  suspended: "danger",
  deactivated: "neutral",
};

export const isAccountStatus = (value: unknown): value is AccountStatus =>
  typeof value === "string" && STATUSES.includes(value);

const isRecord = (value: unknown): value is Row => typeof value === "object" && value !== null;

/** The account summary a person row carries; null when there is none or it is hidden. */
export function accountOf(
  row: Row,
): { id: string; status: AccountStatus; superuser: boolean } | null {
  const account = row.account;
  if (!isRecord(account) || !isAccountStatus(account.status)) return null;
  return {
    id: display(account.id),
    status: account.status,
    superuser: account.is_superuser === true,
  };
}

const isDelivery = (value: unknown): value is DeliveryStatus =>
  typeof value === "string" && DELIVERY.some((status) => status === value);

/** How the latest activation link of an account (or of a creation/resend response) was sent. */
export function deliveryOf(value: unknown): DeliveryStatus | null {
  if (!isRecord(value)) return null;
  const source = isRecord(value.account) ? value.account : value;
  const activation = source.activation;
  return isRecord(activation) && isDelivery(activation.delivery_status)
    ? activation.delivery_status
    : null;
}

export function AccountStatusTag({ status }: { status: AccountStatus | null }) {
  const { t } = useTranslation();
  if (status === null) return <StatusTag status="none" label={t("account.status.none")} />;
  return <StatusTag status={status} tone={TONE[status]} label={t(`account.status.${status}`)} />;
}

/**
 * What happened to the activation e-mail. Without e-mail delivery the operator issues the link
 * from the server (`manage.py issue_activation_link`); the link is never shown in the browser.
 */
export function DeliveryNotice({ status, email }: { status: DeliveryStatus; email: string }) {
  const { t } = useTranslation();
  return (
    <Notice kind={status === "sent" ? "success" : "warning"}>
      {t(`account.delivery.${status}`, { email })}
    </Notice>
  );
}

/**
 * Account operations shared by the people list and the accounts view. `accountId` reads the
 * account of a row; `status` its status. The backend decides what is allowed (it refuses, for
 * instance, changes to your own account or, without being a superuser, to a superuser's).
 */
export function accountActions(
  t: TFunction,
  accountId: (row: Row) => string | null,
  status: (row: Row) => AccountStatus | null,
  onActivation: (row: Row, delivery: DeliveryStatus | null) => void,
  emailEnabled: boolean,
): RowAction[] {
  const post = (row: Row, path: string, body?: Row) =>
    apiRequest(`/api/v1/users/${accountId(row) ?? ""}/${path}/`, { method: "POST", body });
  const has =
    (...states: AccountStatus[]) =>
    (row: Row) => {
      const current = status(row);
      return current !== null && states.includes(current);
    };
  // The caller's `t` may be bound to its own namespace; these texts live in "common".
  const c = (key: string) => t(key, { ns: "common" });
  const reason = { label: c("account.reason"), type: "textarea" as const, required: true };
  return [
    {
      label: c("account.actions.resendActivation"),
      visible: has("pending"),
      confirm: () => c(emailEnabled ? "account.confirm.resend" : "account.confirm.resendManual"),
      run: async (row) => {
        onActivation(row, deliveryOf(await post(row, "resend-activation")));
      },
    },
    {
      label: c("account.actions.activate"),
      visible: has("pending"),
      confirm: () => c("account.confirm.activate"),
      run: (row) => post(row, "activate", {}),
    },
    {
      label: c("account.actions.suspend"),
      visible: has("pending", "active"),
      confirm: () => c("account.confirm.suspend"),
      input: reason,
      run: (row, text) => post(row, "suspend", { reason: text }),
    },
    {
      label: c("account.actions.reactivate"),
      visible: has("suspended", "deactivated"),
      confirm: () => c("account.confirm.reactivate"),
      run: (row) => post(row, "reactivate", {}),
    },
    {
      label: c("account.actions.deactivate"),
      visible: has("pending", "active", "suspended"),
      danger: true,
      confirm: () => c("account.confirm.deactivate"),
      input: reason,
      run: (row, text) => post(row, "deactivate", { reason: text }),
    },
    {
      label: c("account.actions.setPassword"),
      visible: has("pending", "active"),
      confirm: () => c("account.confirm.setPassword"),
      input: { label: c("account.newPassword"), type: "password", required: true },
      run: (row, password) => post(row, "set-password", { new_password: password }),
    },
  ];
}
