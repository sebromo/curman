import { InlineLoading, InlineNotification } from "@carbon/react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

/** Loading indicator for a data view; announced politely to screen readers. */
export function LoadingState({ label }: { label?: string }) {
  const { t } = useTranslation();
  return <InlineLoading role="status" description={label ?? t("status.loading")} />;
}

/** Message shown when a query returned no records. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="cm-empty">
      <p className="cm-empty__title">{title}</p>
      {children && <div className="cm-empty__body">{children}</div>}
    </div>
  );
}

interface NoticeProps {
  kind?: "error" | "warning" | "info" | "success";
  title?: string;
  children: ReactNode;
  onClose?: () => void;
}

/**
 * Inline message. Errors use role="alert" (announced immediately); other kinds use
 * role="status". Not dismissible unless `onClose` is given.
 */
export function Notice({ kind = "error", title, children, onClose }: NoticeProps) {
  const { t } = useTranslation();
  return (
    <InlineNotification
      kind={kind}
      role={kind === "error" ? "alert" : "status"}
      title={title ?? ""}
      lowContrast
      hideCloseButton={!onClose}
      onClose={() => {
        onClose?.();
        return false;
      }}
      statusIconDescription={t(`notice.${kind}`)}
    >
      {children}
    </InlineNotification>
  );
}
