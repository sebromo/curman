# ADR 0002 — Master tables as configurable, versioned formats

- Status: accepted
- Date: 2026-12-12

## Context

Institutions report periodic tabular information (“cuadros maestros”: faculty, students, research,
resources…) whose columns differ between institutions and change when regulators or internal
policies change. Hardcoding those formats would put regulatory content in code, which the
project rules forbid, and nobody has validated which official formats apply.

## Decision

- A `MasterTableDefinition` (code + version) owns typed `MasterTableColumn`s (text, integer,
  decimal, date, boolean, choice; required, key, bounds, allowed values). Columns are editable
  only while the definition is a draft; publishing freezes it and retires the previous published
  version of the same code. A new version copies the columns into a new draft.
- A `MasterTableSnapshot` is one table for a definition, period and unit (unique together),
  optionally linked to a quality process. Rows are JSON objects keyed by column code, validated
  against the frozen columns by `services.check_rows` (types, bounds, allowed values, required,
  duplicate keys, unknown columns).
- Workflow: draft → submitted → approved (or returned to draft with notes). The submitter cannot
  approve. Approved tables are immutable records of the period.
- Row values live in a JSON column rather than an EAV schema: the definition is the schema, the
  row is validated against it, and the whole table is read and written as a unit.
- CurMan ships **no** official formats. A definition records its `source_reference`; whether it
  matches an MEN/CNA format is an institutional validation.

## Consequences

- Ordinary format changes are data changes (a new version), never code changes, and historic
  tables keep the columns they were filled with.
- Cross-table SQL analytics over row values need JSON queries; acceptable for the current scope.
- Data from SIS/LMS or other systems enters master tables only through user file import, never
  through an integration (decision of 2026-12-14).
