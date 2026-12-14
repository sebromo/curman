# ADR 0004 — Dataset views run in PostgreSQL

- Status: accepted
- Date: 2026-12-14

## Context

CurMan's core is a data pipeline: users define tables (master tables), fill them by hand or by
file import, process them, and turn the result into charts, indicators and reports. Before this
decision each consumer kept its own numbers (indicators had their own CSV import and trend
calculation). There was no shared step between "rows" and "charts".

## Decision

- A `TableView` (in `master_tables`) belongs to one format version and stores a JSON `spec`:
  which tables to read (by status), filters, derived columns, grouping, aggregates, output
  columns, sorting and a row limit.
- `master_tables/analysis.py` validates the spec against the format's typed columns and
  translates it into **one ORM query** over the JSONB row values. Values are cast by column type;
  a value that does not match its type (a row kept "as entered" with problems) counts as empty.
- Derived columns and filters come from a **whitelist** (add, sub, mul, div, pct, concat, year,
  month; eq, ne, lt, lte, gt, gte, contains, in, empty, not_empty). There is no expression
  language, no `eval` and no raw SQL from users. Division by zero yields empty.
- Results only include rows of tables in the reader's scope for
  `view_mastertablesnapshot`, whoever saved the view.
- No dataframe library (pandas, polars): PostgreSQL does the work, and results are bounded
  (`MAX_LIMIT` rows).
- Charts, indicators and reports read from views, so every number has one definition.

- A `TableChart` belongs to a view and names its category column, plotted number columns and
  optional series column, validated against the view's output. It is drawn in the browser with
  Carbon Charts (`@carbon/charts-react`), lazy-loaded so the library only loads on chart screens.
  Checked in Chrome under the production Content-Security-Policy (`style-src 'self'`): no
  violations, tooltips work.
- A `TableIndicatorFeed` belongs to a view and names an indicator by code plus the view's period
  column, optional unit-code column, and value (or numerator and denominator) columns, checked
  against the indicator's measurement type. Pushing runs the view for the person pushing and
  calls `indicators.services.record_or_revise` for each row: a new period and unit gets an
  observation, a changed value gets a revision, an equal value is left alone. The push is all or
  nothing, and the indicators module checks the person's permission to record observations.
  A push is refused when the view reads tables of units the person pushing cannot see (their
  result would be a partial figure), when two result rows share a period and unit (one would
  silently revise the other), and while the indicators module is disabled.
  `master_tables` depends on `indicators`, never the reverse, so there is no cycle; the
  indicator's own CSV import stays as a second path.
- A `DatasetReport` (report or dashboard) belongs to a responsible unit and holds ordered
  `ReportBlock`s: text, a view's result as a table, or a saved chart. It stores no numbers: each
  block runs its view when the report opens, for the reader, so every reader sees only rows in
  their scope. A block may only point at views its author can read. The visual PDF is the
  browser's print with a print stylesheet (no server-side rendering library); XLSX export gives
  one sheet per table or chart block through `common/exports`; reportlab stays for tabular PDFs.
- An **issued report** (`IssuedReport`) freezes a report for accreditation or official use: the
  rendered blocks with their numbers, plus copies of each view's format version and spec and each
  chart's settings, the issuer, the time and a note. It can never be changed or deleted, unlike
  the live report, whose numbers move when views are edited or tables approved. Issuing needs
  `issue_datasetreport` and, like feed pushes, a person who sees every unit the views read, so
  the copy is the whole figure; it is read with the report's permission and scope.
- **New format versions.** A view reads one format version. When a new version is published,
  "copy to the current version" copies the view with its active charts and indicator feeds, after
  checking that the spec, each chart and each feed still fit the new columns (all or nothing).
  The copy records its source; the original keeps reading the old version, and reports keep
  their blocks. Indicator series stay continuous through the copied feed. Views that read
  several versions at once are not supported.

## Consequences

- One processing path to test and secure; adding an operation is a reviewed code change.
- Views follow one format version. A new version of a format needs its views recreated or moved
  explicitly (a future "copy view to version" action).
- Heavy cross-format joins are out of scope; when a real need appears, it gets its own ADR.
