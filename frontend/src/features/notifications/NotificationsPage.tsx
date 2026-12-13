import {
  Button,
  Checkbox,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  Toggle,
} from "@carbon/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { EmptyState, LoadingState, Notice, PageHeader, Section } from "@/design-system";
import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useApiData } from "@/shared/api/useApiData";
import { useFormatters } from "@/shared/i18n/format";

type Notification = components["schemas"]["Notification"];
type Preference = components["schemas"]["Preference"];
interface Page {
  count: number;
  results: Notification[];
}

const BASE = "/api/v1/notifications/";

function Preferences() {
  const { t } = useTranslation("notifications");
  const { data, error, reload } = useApiData<Preference[]>(`${BASE}preferences/`, t("errors.load"));
  const [rows, setRows] = useState<Preference[] | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const current = rows ?? data;

  function change(kind: string, field: "in_app" | "email", value: boolean) {
    if (!current) return;
    setRows(current.map((row) => (row.kind === kind ? { ...row, [field]: value } : row)));
  }

  async function save() {
    if (!current) return;
    try {
      await apiRequest(`${BASE}preferences/`, { method: "PUT", body: current });
      setRows(null);
      reload();
      setSaveError(null);
      setMessage(t("saved"));
    } catch (caught) {
      setSaveError(caught instanceof ApiError ? caught.message : t("errors.save"));
    }
  }

  if (error) return <Notice kind="error">{error}</Notice>;
  if (!current) return <LoadingState />;
  return (
    <>
      <TableContainer>
        <Table size="md" aria-label={t("preferences.title")}>
          <TableHead>
            <TableRow>
              <TableHeader>{t("preferences.kind")}</TableHeader>
              <TableHeader>{t("preferences.inApp")}</TableHeader>
              <TableHeader>{t("preferences.email")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {current.map((row) => (
              <TableRow key={row.kind}>
                <TableCell>{t(`kinds.${row.kind}`)}</TableCell>
                <TableCell>
                  <Toggle
                    id={`in-app-${row.kind}`}
                    size="sm"
                    labelText={t("preferences.inApp")}
                    hideLabel
                    toggled={row.in_app ?? true}
                    onToggle={(value) => change(row.kind, "in_app", value)}
                  />
                </TableCell>
                <TableCell>
                  <Toggle
                    id={`email-${row.kind}`}
                    size="sm"
                    labelText={t("preferences.email")}
                    hideLabel
                    toggled={row.email ?? true}
                    onToggle={(value) => change(row.kind, "email", value)}
                  />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      <p className="cm-help">{t("preferences.help")}</p>
      {saveError && <Notice kind="error">{saveError}</Notice>}
      {message && <Notice kind="success">{message}</Notice>}
      <Button size="md" onClick={() => void save()}>
        {t("preferences.save")}
      </Button>
    </>
  );
}

export default function NotificationsPage() {
  const { t } = useTranslation("notifications");
  const format = useFormatters();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const { data, error, loading, reload } = useApiData<Page>(
    `${BASE}?limit=50${unreadOnly ? "&unread=true" : ""}`,
    t("errors.load"),
  );

  async function markRead(ids?: number[]) {
    await apiRequest(`${BASE}mark-read/`, { method: "POST", body: ids ? { ids } : {} });
    reload();
    window.dispatchEvent(new Event("curman:notifications"));
  }

  return (
    <>
      <PageHeader
        title={t("title")}
        actions={
          <Button kind="tertiary" size="md" onClick={() => void markRead()}>
            {t("markAllRead")}
          </Button>
        }
      />
      <Section title={t("inbox")}>
        <Checkbox
          id="unread-only"
          labelText={t("unreadOnly")}
          checked={unreadOnly}
          onChange={(_event, { checked }) => setUnreadOnly(checked)}
        />
        {loading && !data && <LoadingState />}
        {error && <Notice kind="error">{error}</Notice>}
        {data && data.results.length === 0 && <EmptyState title={t("empty")} />}
        {data && data.results.length > 0 && (
          <ul className="cm-notification-list">
            {data.results.map((n) => (
              <li key={n.id} className={n.read_at ? "" : "cm-unread"}>
                <div>
                  <strong>{n.title}</strong>
                  <span className="cm-help">
                    {" "}
                    · {t(`kinds.${n.kind}`)} · {format.dateTime(n.created_at)}
                  </span>
                </div>
                {n.body && <p>{n.body}</p>}
                <div className="cm-row-actions">
                  {n.link && (
                    <Link to={n.link} onClick={() => void markRead([n.id])}>
                      {t("open")}
                    </Link>
                  )}
                  {!n.read_at && (
                    <Button kind="ghost" size="sm" onClick={() => void markRead([n.id])}>
                      {t("markRead")}
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title={t("preferences.title")}>
        <Preferences />
      </Section>
    </>
  );
}
