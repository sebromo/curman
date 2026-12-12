import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";

type Usage = components["schemas"]["Usage"];

interface Props {
  itemId: number;
  label: string;
  onClose: () => void;
}

/** Where an evidence item is reused: every link of any of its versions. */
export default function UsagesPanel({ itemId, label, onClose }: Props) {
  const { t } = useTranslation("evidence");
  const format = useFormatters();
  const [usages, setUsages] = useState<Usage[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    apiRequest<Usage[]>(`/api/v1/evidence/items/${itemId}/usages/`)
      .then((rows) => {
        if (active) setUsages(rows);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [itemId]);

  return (
    <section className="card" aria-labelledby="evidence-usages-title">
      <div className="card-header">
        <h2 id="evidence-usages-title">{t("usages.title", { label })}</h2>
        <button type="button" onClick={onClose}>
          {t("review.close")}
        </button>
      </div>
      {failed && (
        <p className="error" role="alert">
          {t("usages.loadFailed")}
        </p>
      )}
      {usages === null && !failed && <p>{t("review.loading")}</p>}
      {usages !== null && usages.length === 0 && <p>{t("usages.empty")}</p>}
      {usages !== null && usages.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>{t("usages.target")}</th>
              <th>{t("columns.version")}</th>
              <th>{t("usages.purpose")}</th>
              <th>{t("usages.linkedAt")}</th>
            </tr>
          </thead>
          <tbody>
            {usages.map((usage) => (
              <tr key={usage.link_id}>
                <td>{usage.target_label}</td>
                <td>{usage.version}</td>
                <td>{usage.purpose}</td>
                <td>{format.dateTime(usage.linked_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
