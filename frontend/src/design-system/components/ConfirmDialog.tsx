import { Modal } from "@carbon/react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

interface Props {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Confirmation for irreversible or sensitive operations (publish, close, approve, delete…). */
export default function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}: Props) {
  const { t } = useTranslation();
  if (!open) return null;
  return (
    <Modal
      open
      size="sm"
      danger={danger}
      modalHeading={title}
      primaryButtonText={confirmLabel}
      secondaryButtonText={t("table.cancel")}
      primaryButtonDisabled={busy}
      onRequestSubmit={onConfirm}
      onRequestClose={onCancel}
      closeButtonLabel={t("dialog.close")}
    >
      {children}
    </Modal>
  );
}
