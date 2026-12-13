import { Notification as NotificationIcon, NotificationNew } from "@carbon/icons-react";
import { HeaderGlobalAction } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router-dom";

import { apiRequest } from "@/shared/api/client";

const POLL_MS = 60_000;

/** Header action with the unread count; refreshes on navigation, every minute and on demand. */
export default function NotificationBell() {
  const { t } = useTranslation("notifications");
  const navigate = useNavigate();
  const location = useLocation();
  const [count, setCount] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      apiRequest<{ count: number }>("/api/v1/notifications/unread-count/")
        .then((body) => {
          if (!cancelled) setCount(body.count);
        })
        .catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, POLL_MS);
    window.addEventListener("curman:notifications", load);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.removeEventListener("curman:notifications", load);
    };
  }, [location.pathname]);

  const label = count > 0 ? t("bellUnread", { count }) : t("bell");
  return (
    <HeaderGlobalAction
      aria-label={label}
      tooltipAlignment="end"
      isActive={location.pathname === "/notifications"}
      onClick={() => void navigate("/notifications")}
    >
      {count > 0 ? <NotificationNew size={20} /> : <NotificationIcon size={20} />}
    </HeaderGlobalAction>
  );
}
