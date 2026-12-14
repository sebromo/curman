# Indicadores institucionales

The `indicators` module maintains institutional indicator definitions and their periodic results.
Definitions and observations are scoped to an organizational unit; API access is filtered by the
actor's grants for that unit and its descendants.

## Definition lifecycle

1. An authorized user creates a draft with a stable code, name, operational definition, dimension,
   measurement type, unit, frequency, source, responsible unit, effective dates, and optional target
   and population.
2. Percentage, rate, and ratio definitions must specify numerator and denominator meanings.
3. Users with `publish_indicatordefinition` publish drafts. Publishing a later version retires the
   previous current version without changing its historical definition.
4. A new version is copied from the current published definition, requires a reason, and remains a
   draft until edited and published. Published and retired definitions cannot be edited or deleted.
5. A current definition can be retired; retirement does not remove its observations.

## Periodic observations

An observation is unique for a definition, reporting period, and responsible unit. The unit defaults
to the definition's responsible unit; a more specific descendant unit may be selected. To record a
percentage, rate, or ratio, submit numerator and positive denominator; percentages are calculated
as numerator / denominator * 100, while rates and ratios use numerator / denominator. Count,
average, and currency definitions accept a direct value. Each record requires a source and may
include notes.

Observations cannot be overwritten or deleted. Corrections append a numbered revision with the
corrected value/components, source, notes, actor, and timestamp. The original and all earlier
revisions remain queryable. Writes and revisions are audited.

## API and screens

- `/api/v1/indicators/definitions/`: paginated, searchable catalog; supports draft create/edit,
  publish, new-version, and retire actions.
- `/api/v1/indicators/observations/`: paginated observations and result registration.
- `/api/v1/indicators/observations/{id}/revisions/`: paginated observation revision history.
- `/api/v1/indicators/observations/{id}/revise/`: append a correction.
- `/api/v1/indicators/definitions/{id}/trend/?unit=`: series per unit with every period's latest
  value, revision count, validation state and the definition version it was measured with, plus
  target, baseline and thresholds. `comparable` is false when the series mixes definition versions.
- `/api/v1/indicators/observations/{id}/validate/`: records a validation decision (validated or
  rejected with notes) on the latest revision. The person who recorded the data cannot validate
  it. Validations are append-only.
- `/api/v1/indicators/imports/`: CSV import in two steps. `upload` (multipart: `definition`,
  `file`, `mode` = `create` | `revise`) parses and checks every row without saving and returns the
  preview with per-line problems; `apply` writes all rows in one transaction (only the uploader,
  only if there are no problems); `discard` abandons it. Limits: UTF-8, comma or semicolon,
  2 MB, 5000 rows. Columns: `period`, `unit_code`, `value` (or `numerator` + `denominator`),
  `qualitative_value`, `source`, `notes`.
- **Threshold alerts**: when a value is validated, it is compared with the warning and critical
  thresholds by direction. Higher is better: at or below the threshold. Lower is better: at or
  above it. Within a range: at least that far from the target (thresholds are tolerances). Not
  applicable, qualitative values or no thresholds: no alert. The level is stored on the
  validation (`alert_level`, append-only), shown as a *Threshold* tag in the trend table and in
  `alert_level` of observations and trend points. Warning and critical levels notify (kind
  `indicator_alert`, in-app and e-mail by preference) the definition's responsible person and
  the people whose role lets them manage indicators for the unit (granted on the unit, a parent
  or the institution), not the validator; once per value and level.
- The Indicators screen lists definitions and results, provides draft lifecycle actions, registers
  observations, displays paginated revision history, shows the trend chart (with a data table and
  validate/reject controls) and runs the CSV import with preview.

Definitions also carry purpose, desired direction (higher/lower/range/none), baseline and baseline
period, warning and critical thresholds, calculation rules, disaggregation, responsible person and
links to framework nodes. The `qualitative` measurement type records a text result instead of a
number.

## Current limits

Not included: configurable rate multipliers, and direct links between indicator results and
quality-process requirements. These require explicit product decisions and
are not implied by the current API. Indicators will never be fed by integrations with
institutional systems; the planned source is a dataset view (see `docs/MODULES.md`).
