import {
  Button,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@carbon/react";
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
    <section className="cm-section" aria-labelledby="evidence-usages-title">
      <div className="cm-section__header">
        <h2 id="evidence-usages-title">{t("usages.title", { label })}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("review.close")}
        </Button>
      </div>
      {failed && (
        <p className="cm-error" role="alert">
          {t("usages.loadFailed")}
        </p>
      )}
      {usages === null && !failed && <p>{t("review.loading")}</p>}
      {usages !== null && usages.length === 0 && <p>{t("usages.empty")}</p>}
      {usages !== null && usages.length > 0 && (
        <Table size="sm">
          <TableHead>
            <TableRow>
              <TableHeader>{t("usages.target")}</TableHeader>
              <TableHeader>{t("columns.version")}</TableHeader>
              <TableHeader>{t("usages.purpose")}</TableHeader>
              <TableHeader>{t("usages.linkedAt")}</TableHeader>
            </TableRow>
          </TableHead>
          <TableBody>
            {usages.map((usage) => (
              <TableRow key={usage.link_id}>
                <TableCell>{usage.target_label}</TableCell>
                <TableCell>{usage.version}</TableCell>
                <TableCell>{usage.purpose}</TableCell>
                <TableCell>{format.dateTime(usage.linked_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  );
}
