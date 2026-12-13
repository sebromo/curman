# ADR 0001 — Report export libraries

- Status: accepted
- Date: 2026-12-12

## Context

Process reports, master tables and survey results must be exportable as PDF, XLSX and CSV.
CSV is in the standard library. XLSX and PDF need libraries; the stack rules forbid new
infrastructure but not ordinary Python dependencies.

## Decision

- `openpyxl` for XLSX and `reportlab` (open-source toolkit, BSD licence) for PDF, both pure Python,
  generated synchronously inside the request by `backend/common/exports.py`.
- No headless browser, no external rendering service, no background queue.
- Every text cell written to CSV/XLSX goes through `safe_cell`, which prefixes `'` to values that
  start with `=`, `+`, `-`, `@`, tab or carriage return (unless they are plain numbers), to neutralise
  spreadsheet formula injection.

## Consequences

- No extra containers or recurring cost. `reportlab` brings `pillow` as a transitive dependency.
- PDF layout is programmatic (tables and headings), not a designed template.
- Very large exports are bounded by the request timeout; if that becomes a measured problem the
  fallback is a management command that writes the file to private storage.
