import { Button, TextArea } from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { ApiError, apiRequest } from "@/shared/api/client";
import type { components } from "@/shared/api/schema";
import { useFormatters } from "@/shared/i18n/format";

type Review = components["schemas"]["EvidenceReview"];

interface Props {
  versionId: number;
  label: string;
  canVerify: boolean;
  onDone: () => void;
  onClose: () => void;
}

/** Verification of one file version: decision with notes, plus its review history. */
export default function ReviewPanel({ versionId, label, canVerify, onDone, onClose }: Props) {
  const { t } = useTranslation("evidence");
  const format = useFormatters();
  const [reviews, setReviews] = useState<Review[] | null>(null);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    apiRequest<Review[]>(`/api/v1/evidence/versions/${versionId}/reviews/`)
      .then((rows) => {
        if (active) setReviews(rows);
      })
      .catch(() => {
        if (active) setError(t("review.loadFailed"));
      });
    return () => {
      active = false;
    };
  }, [versionId, reload, t]);

  async function decide(approve: boolean) {
    setError(null);
    try {
      await apiRequest(`/api/v1/evidence/versions/${versionId}/verify/`, {
        method: "POST",
        body: { approve, notes },
      });
      setNotes("");
      setReload((n) => n + 1);
      onDone();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : t("review.failed"));
    }
  }

  return (
    <section className="cm-section" aria-labelledby="evidence-review-title">
      <div className="cm-section__header">
        <h2 id="evidence-review-title">{t("review.title", { label })}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("review.close")}
        </Button>
      </div>
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {canVerify && (
        <div className="cm-form">
          <TextArea
            id="evidence-review-notes"
            labelText={t("review.notes")}
            helperText={t("review.notesHint")}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
          />
          <div className="cm-actions">
            <Button kind="tertiary" size="sm" type="button" onClick={() => void decide(true)}>
              {t("review.approve")}
            </Button>
            <Button kind="tertiary" size="sm" type="button" onClick={() => void decide(false)}>
              {t("review.reject")}
            </Button>
          </div>
        </div>
      )}
      <h3>{t("review.history")}</h3>
      {reviews === null && !error && <p>{t("review.loading")}</p>}
      {reviews !== null && reviews.length === 0 && <p>{t("review.empty")}</p>}
      {reviews !== null && reviews.length > 0 && (
        <ul>
          {reviews.map((review) => (
            <li key={review.id}>
              <strong>{t(`enums.status.${review.decision}`)}</strong> — {review.actor_username} ·{" "}
              {format.dateTime(review.occurred_at)}
              {review.notes && <p>{review.notes}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
