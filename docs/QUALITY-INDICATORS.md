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
- The Indicators screen lists definitions and results, provides draft lifecycle actions, registers
  observations, and displays paginated revision history.

## Current limits

This phase does not include CSV imports, automatic calculations from institutional systems,
configurable rate multipliers, charts/trend dashboards, indicator-to-framework mappings, or direct
links between indicator results and quality-process requirements. These require explicit product
decisions and are not implied by the current API.
