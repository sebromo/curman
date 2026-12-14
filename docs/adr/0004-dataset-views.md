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
- Charts, indicators and reports will read from views, so every number has one definition.

- A `TableChart` belongs to a view and names its category column, plotted number columns and
  optional series column, validated against the view's output. It is drawn in the browser with
  Carbon Charts (`@carbon/charts-react`), lazy-loaded so the library only loads on chart screens.
  Checked in Chrome under the production Content-Security-Policy (`style-src 'self'`): no
  violations, tooltips work.

## Consequences

- One processing path to test and secure; adding an operation is a reviewed code change.
- Views follow one format version. A new version of a format needs its views recreated or moved
  explicitly (a future "copy view to version" action).
- Heavy cross-format joins are out of scope; when a real need appears, it gets its own ADR.
