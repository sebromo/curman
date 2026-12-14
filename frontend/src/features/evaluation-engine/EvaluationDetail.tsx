import {
  Button,
  Checkbox,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TextArea,
  TextInput,
} from "@carbon/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { BASE, listAll, post } from "./api";
import type { Criterion, Progress, ScaleLevel, Score } from "./api";

interface Props {
  id: number;
  modelId: number;
  label: string;
  open: boolean;
  onClose: () => void;
}

interface Draft {
  value: string;
  applicable: boolean;
  narrative: string;
}

/** Scoring, progress, evaluator assignments and calculated results of one evaluation. */
export default function EvaluationDetail({ id, modelId, label, open, onClose }: Props) {
  const { t } = useTranslation("evaluation");
  const { can } = useAccess();
  const format = useFormatters();
  const [criteria, setCriteria] = useState<Criterion[] | null>(null);
  const [levels, setLevels] = useState<ScaleLevel[]>([]);
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const canScore = open && can("evaluation_engine.change_evaluation");

  useEffect(() => {
    let active = true;
    Promise.all([
      listAll<Criterion>(`${BASE}/criteria/?model=${modelId}`),
      listAll<ScaleLevel>(`${BASE}/levels/?model=${modelId}`),
      listAll<Score>(`${BASE}/scores/?evaluation=${id}`),
      apiRequest<Progress>(`${BASE}/evaluations/${id}/progress/`),
    ])
      .then(([allCriteria, allLevels, scores, current]) => {
        if (!active) return;
        const next: Record<number, Draft> = {};
        for (const score of scores) {
          next[score.criterion] = {
            value: score.value ?? "",
            applicable: score.applicable ?? true,
            narrative: score.narrative ?? "",
          };
        }
        setCriteria(allCriteria);
        setLevels(allLevels);
        setDrafts(next);
        setProgress(current);
      })
      .catch(() => {
        if (active) setError(t("detail.loadFailed"));
      });
    return () => {
      active = false;
    };
  }, [id, modelId, t]);

  const parents = new Set((criteria ?? []).map((c) => c.parent).filter((p) => p != null));
  const leaves = (criteria ?? []).filter((c) => !parents.has(c.id));
  const draftFor = (criterionId: number): Draft =>
    drafts[criterionId] ?? { value: "", applicable: true, narrative: "" };
  const change = (criterionId: number, patch: Partial<Draft>) =>
    setDrafts((all) => ({ ...all, [criterionId]: { ...draftFor(criterionId), ...patch } }));

  async function save(criterionId: number) {
    setError(null);
    setSaved(null);
    const draft = draftFor(criterionId);
    try {
      await post(`${BASE}/evaluations/${id}/score/`, {
        criterion: criterionId,
        value: draft.applicable && draft.value !== "" ? draft.value : null,
        applicable: draft.applicable,
        narrative: draft.narrative,
      });
      setSaved(criterionId);
      setProgress(await apiRequest<Progress>(`${BASE}/evaluations/${id}/progress/`));
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : t("detail.saveFailed"));
    }
  }

  async function calculate() {
    setError(null);
    try {
      await post(`${BASE}/evaluations/${id}/calculate/`);
      setRefresh((n) => n + 1);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : t("detail.saveFailed"));
    }
  }

  return (
    <section className="cm-section" aria-labelledby="evaluation-detail-title">
      <div className="cm-section__header">
        <h2 id="evaluation-detail-title">{label}</h2>
        <Button kind="ghost" size="sm" type="button" onClick={onClose}>
          {t("actions.closePanel")}
        </Button>
      </div>
      {error && (
        <p className="cm-error" role="alert">
          {error}
        </p>
      )}
      {progress && (
        <p>
          {t("detail.progress", {
            done: progress.scored + progress.not_applicable,
            total: progress.leaf_count,
            percent: format.percent(progress.percent / 100),
          })}
          {progress.missing.length > 0 &&
            ` ${t("detail.missing", { codes: progress.missing.join(", ") })}`}
        </p>
      )}
      {criteria === null && !error && <p>{t("detail.loading")}</p>}
      {criteria !== null && leaves.length === 0 && <p>{t("detail.noCriteria")}</p>}
      {leaves.length > 0 && (
        <Table size="sm">
          <TableHead>
            <TableRow>
              <TableHeader>{t("columns.code")}</TableHeader>
              <TableHeader>{t("columns.name")}</TableHeader>
              <TableHeader>{t("detail.value")}</TableHeader>
              <TableHeader>{t("detail.applicable")}</TableHeader>
              <TableHeader>{t("detail.narrative")}</TableHeader>
              {canScore && <TableHeader>{t("detail.save")}</TableHeader>}
            </TableRow>
          </TableHead>
          <TableBody>
            {leaves.map((criterion) => {
              const draft = draftFor(criterion.id);
              const name = `${criterion.code} ${criterion.name}`;
              return (
                <TableRow key={criterion.id}>
                  <TableCell>{criterion.code}</TableCell>
                  <TableCell>{criterion.name}</TableCell>
                  <TableCell>
                    {levels.length > 0 ? (
                      <Select
                        id={`criterion-value-${criterion.id}`}
                        labelText={t("detail.valueFor", { name })}
                        hideLabel
                        size="sm"
                        value={draft.value}
                        disabled={!canScore || !draft.applicable}
                        onChange={(event) => change(criterion.id, { value: event.target.value })}
                      >
                        <SelectItem value="" text="—" />
                        {levels.map((level) => (
                          <SelectItem
                            key={level.id}
                            value={level.value}
                            text={`${level.value} · ${level.label}`}
                          />
                        ))}
                      </Select>
                    ) : (
                      <TextInput
                        id={`criterion-value-${criterion.id}`}
                        type="number"
                        step="any"
                        size="sm"
                        labelText={t("detail.valueFor", { name })}
                        hideLabel
                        value={draft.value}
                        disabled={!canScore || !draft.applicable}
                        onChange={(event) => change(criterion.id, { value: event.target.value })}
                      />
                    )}
                  </TableCell>
                  <TableCell>
                    <Checkbox
                      id={`criterion-applicable-${criterion.id}`}
                      labelText={t("detail.applicableFor", { name })}
                      hideLabel
                      checked={draft.applicable}
                      disabled={!canScore}
                      onChange={(event) =>
                        change(criterion.id, { applicable: event.target.checked })
                      }
                    />
                  </TableCell>
                  <TableCell>
                    <TextArea
                      id={`criterion-narrative-${criterion.id}`}
                      labelText={t("detail.narrativeFor", { name })}
                      hideLabel
                      rows={2}
                      value={draft.narrative}
                      disabled={!canScore}
                      onChange={(event) => change(criterion.id, { narrative: event.target.value })}
                    />
                  </TableCell>
                  {canScore && (
                    <TableCell>
                      <Button
                        kind="tertiary"
                        size="sm"
                        type="button"
                        aria-label={t("detail.saveFor", { name })}
                        onClick={() => void save(criterion.id)}
                      >
                        {saved === criterion.id ? t("detail.saved") : t("detail.save")}
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
      {canScore && (
        <Button kind="tertiary" size="sm" type="button" onClick={() => void calculate()}>
          {t("actions.calculate")}
        </Button>
      )}
      <ResourceList
        title={t("detail.assignments")}
        endpoint={`${BASE}/assignments/?evaluation=${id}`}
        searchable={false}
        createPermission="evaluation_engine.assign_evaluator"
        fixedValues={{ evaluation: id }}
        columns={[
          { key: "evaluator_username", label: t("detail.evaluator") },
          {
            key: "criterion_code",
            label: t("detail.scope"),
            render: (row) => display(row.criterion_code) || t("detail.allCriteria"),
          },
          {
            key: "is_active",
            label: t("columns.status"),
            render: (row) => (row.is_active === true ? t("detail.active") : t("detail.ended")),
          },
        ]}
        fields={
          open
            ? [
                {
                  name: "evaluator",
                  label: t("detail.evaluator"),
                  type: "relation",
                  endpoint: "/api/v1/users/?is_active=true",
                  optionLabel: "username",
                  required: true,
                },
                {
                  name: "criterion",
                  label: t("detail.scope"),
                  type: "relation",
                  endpoint: `${BASE}/criteria/?model=${modelId}`,
                  optionLabel: "code",
                },
              ]
            : undefined
        }
        rowActions={[
          {
            label: t("detail.end"),
            visible: (row) =>
              open && row.is_active === true && can("evaluation_engine.assign_evaluator"),
            run: (row) => post(`${BASE}/assignments/${display(row.id)}/end/`),
          },
        ]}
      />
      <ResourceList
        title={t("sections.results")}
        endpoint={`${BASE}/results/?evaluation=${id}`}
        searchable={false}
        refreshKey={refresh}
        columns={[
          { key: "sequence", label: t("columns.sequence") },
          { key: "total", label: t("columns.total") },
          { key: "band_label", label: t("detail.band") },
          {
            key: "is_final",
            label: t("columns.final"),
            render: (row) => (row.is_final === true ? t("detail.yes") : t("detail.no")),
          },
          { key: "reason", label: t("detail.reason") },
          {
            key: "calculated_at",
            label: t("detail.calculatedAt"),
            render: (row) => format.dateTime(display(row.calculated_at)),
          },
        ]}
      />
    </section>
  );
}
