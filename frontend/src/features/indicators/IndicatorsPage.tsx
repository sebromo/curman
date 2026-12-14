import { Button, TextArea } from "@carbon/react";
import { useState } from "react";
import type { SubmitEvent } from "react";
import { useTranslation } from "react-i18next";

import { useAccess } from "@/app/AccessContext";
import { ApiError, apiRequest } from "@/shared/api/client";
import ResourceList, { display } from "@/shared/components/ResourceList";
import type { Row } from "@/shared/components/ResourceList";
import { useFormatters } from "@/shared/i18n/format";

import { createDefinitionVersion, INDICATORS } from "./api";
import type { IndicatorObservation } from "./api";
import IndicatorEditor from "./IndicatorEditor";
import ImportPanel from "./ImportPanel";
import ObservationHistory from "./ObservationHistory";
import TrendPanel from "./TrendPanel";
import { PageHeader, StatusTag } from "@/design-system";
import { useInstitutionRelations } from "@/shared/institution/relations";

function isObservation(value: Row): value is Row & IndicatorObservation {
  return (
    typeof value.id === "number" &&
    typeof value.definition_code === "string" &&
    typeof value.period === "string"
  );
}

function NewVersionForm({
  definitionId,
  onCreated,
  onCancel,
}: {
  definitionId: number;
  onCreated: (id: number) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation("indicators");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const changeReason = new FormData(event.currentTarget).get("change_reason");
    if (typeof changeReason !== "string") return;
    try {
      const version = await createDefinitionVersion(definitionId, changeReason);
      onCreated(version.id);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : t("errors.version"));
    }
  }

  return (
    <section className="cm-section">
      <h2>{t("version.title")}</h2>
      <form className="cm-form cm-form--compact" onSubmit={(event) => void submit(event)}>
        <TextArea
          id="indicator-change-reason"
          labelText={t("fields.changeReason")}
          name="change_reason"
          required
        />
        {error && (
          <p className="cm-error" role="alert">
            {error}
          </p>
        )}
        <div className="cm-actions">
          <Button type="submit">{t("actions.createVersion")}</Button>
          <Button kind="secondary" type="button" onClick={onCancel}>
            {t("actions.cancel")}
          </Button>
        </div>
      </form>
    </section>
  );
}

export default function IndicatorsPage() {
  const { t } = useTranslation("indicators");
  const relations = useInstitutionRelations();
  const { can } = useAccess();
  const format = useFormatters();
  const [refresh, setRefresh] = useState(0);
  const [editingDefinition, setEditingDefinition] = useState<number | null>(null);
  const [newVersionOf, setNewVersionOf] = useState<number | null>(null);
  const [selectedObservation, setSelectedObservation] = useState<IndicatorObservation | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [trendOf, setTrendOf] = useState<number | null>(null);
  const [showImport, setShowImport] = useState(false);

  async function post(path: string, body?: unknown) {
    await apiRequest(path, { method: "POST", body });
    setRefresh((value) => value + 1);
    setActionError(null);
  }

  const fields = (group: string, values: readonly string[]) =>
    values.map((value) => ({ value, label: t(`${group}.${value}`) }));

  return (
    <>
      <PageHeader
        title={t("title")}
        description={t("intro")}
        actions={
          can("indicators.add_indicatorobservation") ? (
            <Button kind="tertiary" size="md" onClick={() => setShowImport(!showImport)}>
              {showImport ? t("import.hide") : t("import.show")}
            </Button>
          ) : undefined
        }
      />
      {showImport && <ImportPanel onApplied={() => setRefresh((value) => value + 1)} />}
      {trendOf !== null && (
        <TrendPanel key={trendOf} definitionId={trendOf} onClose={() => setTrendOf(null)} />
      )}
      {actionError && (
        <p className="cm-error" role="alert">
          {actionError}
        </p>
      )}
      {newVersionOf !== null && (
        <NewVersionForm
          definitionId={newVersionOf}
          onCancel={() => setNewVersionOf(null)}
          onCreated={(id) => {
            setNewVersionOf(null);
            setEditingDefinition(id);
          }}
        />
      )}
      {editingDefinition !== null && (
        <IndicatorEditor
          key={editingDefinition}
          definitionId={editingDefinition}
          onCancel={() => setEditingDefinition(null)}
          onSaved={() => {
            setEditingDefinition(null);
            setRefresh((value) => value + 1);
          }}
        />
      )}
      <ResourceList
        title={t("sections.definitions")}
        endpoint={`${INDICATORS}/definitions/`}
        refreshKey={refresh}
        createPermission="indicators.add_indicatordefinition"
        columns={[
          { key: "code", label: t("columns.code") },
          {
            key: "name",
            label: t("columns.name"),
            render: (row) =>
              t("columns.versionedName", {
                name: display(row.name),
                version: display(row.version),
              }),
          },
          {
            key: "measurement_type",
            label: t("fields.measurementType"),
            render: (row) => t(`measurement.${display(row.measurement_type)}`),
          },
          { key: "responsible_unit_label", label: t("columns.unit") },
          {
            key: "status",
            label: t("columns.status"),
            render: (row) => (
              <StatusTag status={display(row.status)} label={t(`status.${display(row.status)}`)} />
            ),
          },
          {
            key: "observation_count",
            label: t("columns.observations"),
            render: (row) => format.number(Number(row.observation_count ?? 0)),
          },
        ]}
        fields={[
          { name: "code", label: t("fields.code"), type: "text", required: true },
          { name: "name", label: t("fields.name"), type: "text", required: true },
          { name: "definition", label: t("fields.definition"), type: "textarea", required: true },
          { name: "dimension", label: t("fields.dimension"), type: "text", required: true },
          {
            name: "measurement_type",
            label: t("fields.measurementType"),
            type: "select",
            required: true,
            options: fields("measurement", [
              "count",
              "percentage",
              "rate",
              "average",
              "ratio",
              "currency",
              "qualitative",
            ]),
          },
          {
            name: "direction",
            label: t("fields.direction"),
            type: "select",
            options: fields("direction", ["higher", "lower", "range", "none"]),
          },
          { name: "unit", label: t("fields.unit"), type: "text", required: true },
          {
            name: "frequency",
            label: t("fields.frequency"),
            type: "select",
            required: true,
            options: fields("frequency", [
              "monthly",
              "quarterly",
              "semester",
              "annual",
              "event_based",
              "other",
            ]),
          },
          { name: "source", label: t("fields.source"), type: "textarea", required: true },
          { name: "population", label: t("fields.population"), type: "textarea" },
          { name: "numerator_definition", label: t("fields.numerator"), type: "textarea" },
          { name: "denominator_definition", label: t("fields.denominator"), type: "textarea" },
          { name: "target", label: t("fields.target"), type: "number" },
          { name: "baseline_value", label: t("fields.baseline"), type: "number" },
          { name: "baseline_period", label: t("fields.baselinePeriod"), type: "text" },
          { name: "threshold_warning", label: t("fields.thresholdWarning"), type: "number" },
          {
            name: "threshold_critical",
            label: t("fields.thresholdCritical"),
            type: "number",
            helperText: t("help.thresholds"),
          },
          { name: "purpose", label: t("fields.purpose"), type: "textarea" },
          relations.unit({
            name: "responsible_unit",
            label: t("fields.responsibleUnit"),
            required: true,
            activeOnly: true,
          }),
          {
            name: "effective_from",
            label: t("fields.effectiveFrom"),
            type: "date",
            required: true,
          },
          { name: "effective_until", label: t("fields.effectiveUntil"), type: "date" },
        ]}
        rowActions={[
          {
            label: t("actions.trend"),
            visible: (row) => row.status !== "draft",
            run: (row) => {
              setTrendOf(Number(row.id));
              return Promise.resolve();
            },
          },
          {
            label: t("actions.edit"),
            visible: (row) =>
              row.status === "draft" && can("indicators.change_indicatordefinition"),
            run: (row) => {
              setEditingDefinition(Number(row.id));
              return Promise.resolve();
            },
          },
          {
            label: t("actions.publish"),
            visible: (row) =>
              row.status === "draft" && can("indicators.publish_indicatordefinition"),
            confirm: (row) => t("common:confirm.publish", { name: display(row.name) }),
            run: (row) => post(`${INDICATORS}/definitions/${display(row.id)}/publish/`),
          },
          {
            label: t("actions.createVersion"),
            visible: (row) =>
              row.status === "published" &&
              row.is_current === true &&
              can("indicators.change_indicatordefinition"),
            run: (row) => {
              setNewVersionOf(Number(row.id));
              return Promise.resolve();
            },
          },
          {
            label: t("actions.retire"),
            visible: (row) =>
              row.status === "published" &&
              row.is_current === true &&
              can("indicators.change_indicatordefinition"),
            confirm: (row) => t("common:confirm.retire", { name: display(row.name) }),
            danger: true,
            run: (row) => post(`${INDICATORS}/definitions/${display(row.id)}/retire/`),
          },
        ]}
      />
      {selectedObservation && (
        <ObservationHistory
          observation={selectedObservation}
          onClose={() => setSelectedObservation(null)}
          onRevised={() => {
            setSelectedObservation(null);
            setRefresh((value) => value + 1);
          }}
        />
      )}
      <ResourceList
        title={t("sections.observations")}
        endpoint={`${INDICATORS}/observations/`}
        refreshKey={refresh}
        createPermission="indicators.add_indicatorobservation"
        columns={[
          { key: "definition_code", label: t("columns.code") },
          { key: "definition_name", label: t("columns.name") },
          { key: "period", label: t("columns.period") },
          { key: "unit_label", label: t("columns.unit") },
          {
            key: "latest_value",
            label: t("columns.value"),
            render: (row) => {
              const latest = row.latest_revision;
              if (typeof latest !== "object" || latest === null || !("value" in latest)) {
                return t("noValue");
              }
              if (latest.value === null && "qualitative_value" in latest) {
                return display(latest.qualitative_value);
              }
              return format.number(Number(latest.value));
            },
          },
          {
            key: "latest_source",
            label: t("columns.source"),
            render: (row) => {
              const latest = row.latest_revision;
              return typeof latest === "object" && latest !== null && "source" in latest
                ? display(latest.source)
                : "";
            },
          },
        ]}
        fields={[
          {
            name: "definition",
            label: t("fields.definition"),
            type: "relation",
            endpoint: `${INDICATORS}/definitions/?status=published&is_current=true`,
            optionLabel: "name",
            emptyMessage: t("noPublishedDefinitions"),
            required: true,
          },
          { name: "period", label: t("fields.period"), type: "text", required: true },
          relations.unit({
            name: "responsible_unit",
            label: t("fields.responsibleUnit"),
            required: false,
            activeOnly: true,
          }),
          { name: "value", label: t("fields.value"), type: "number" },
          { name: "numerator", label: t("fields.numeratorValue"), type: "number" },
          { name: "denominator", label: t("fields.denominatorValue"), type: "number" },
          { name: "source", label: t("fields.source"), type: "text", required: true },
          { name: "notes", label: t("fields.notes"), type: "textarea" },
        ]}
        rowActions={[
          {
            label: t("actions.history"),
            visible: (row) => can("indicators.view_indicatorobservation") && isObservation(row),
            run: (row) => {
              if (isObservation(row)) setSelectedObservation(row);
              return Promise.resolve();
            },
          },
        ]}
      />
    </>
  );
}
