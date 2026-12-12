# Regulatory framework

Colombian higher-education regulation (CNA, CESU, MEN) changes over time. CurMan therefore treats a
framework as **versioned, verified data** interpreted by a generic engine — never as rules in code.

## Principles

1. **Data-driven.** Factors, characteristics, aspects, weights, requirements and procedures are
   rows, not Python or React code. Node types (levels of the hierarchy) are also data.
2. **Versioned.** A `FrameworkVersion` has effective dates, sources, transitional provisions and
   may supersede another version. Old versions are never overwritten.
3. **Reproducible.** Processes and evaluations must reference the exact version used. A new
   version must never alter an existing process (the referencing models arrive with the
   self-evaluation / accreditation / registration modules).
4. **Verified.** Content carries a verification status; only validated content may be published.
5. **No code change for ordinary updates.** New instruments and new framework versions are
   entered through administration, reviewed and published.
6. **Original wording is authoritative.** English text is an explicit, non-authoritative `*_en`
   translation. Source documents keep their official language.

## Implemented data model (`backend/apps/regulatory_framework`)

| Model | Purpose |
| --- | --- |
| `RegulatoryInstrument` | Law, decree, resolution, agreement, guideline…: authority, type, number/year, official name, publication/effective/end dates, official URL, legal status, verification status |
| `InstrumentRelation` | Directed relation between instruments: amends, repeals, replaces, supersedes, implements, develops, references |
| `RegulatoryFramework` | A family of structures (e.g. a CNA model) with domain (`cna`, `men`, `other`) |
| `FrameworkVersion` | A dated version: status, verification status, effective period, supersession, instruments (sources), transitional provisions, publisher and timestamp |
| `FrameworkNodeType` | Data-defined hierarchy level of a framework (code, name, level) |
| `FrameworkNode` | An element of a version's structure; parent/child, source instrument and reference (article, page), verification status |

Status values (`VersionStatus`): `draft → in_review → published → superseded`.
Verification (`VerificationStatus`): `pending_validation`, `institutionally_validated`,
`officially_verified`. Draft and pending content is never treated as an official requirement.

### Guarantees enforced today

- Database constraints: ordered effective periods; a published/superseded version must have
  `published_at`, an effective date and non-pending verification; no self-supersession or
  self-relation; unique version labels, node codes and instrument identities.
- Allowed status transitions only (no skipping review). A **published version and its structure
  are immutable**: any edit or delete raises `PublishedRecordError`; the only permitted change is
  becoming `superseded` (which sets the end date). Structure edits check the stored status, so stale
  in-memory objects cannot bypass the lock.
- Node hierarchy validation: type must belong to the same framework, parent must be in the same
  version and strictly shallower (this also prevents cycles).
- Publication goes through `services.publish_version` (transactional, row-locked, requires the
  `publish_frameworkversion` permission) and supersedes the previous version atomically.
- Django admin exposes all models; status changes happen only through the submit/publish actions,
  and nodes of non-draft versions are read-only.

## Not implemented yet

- **No regulatory content has been loaded.** The initial baseline must be investigated and loaded
  from official sources in the next stage.
- Official source document upload (needs the evidence storage module).
- Applicability rules (process type, filing date, transitional regimes), impact analysis,
  approval records beyond the publisher, change log, scoring configuration/weights, workflow
  definitions, administration screens and REST endpoints for this module.
- Processes pinning a framework version (depends on the process modules).
- Overlap protection between published versions' effective periods (overlaps can be legitimate
  during transitions; decide the rule with the institution).
- Audit trail integration.

## Source inventory to verify (not loaded, not validated)

Per the product definition, the baseline must be verified directly against official CNA, CESU,
MEN and Colombian legal sources before loading, with each structure traceable to its source:

- **CNA:** Acuerdo CESU 01 de 2025; updated accreditation model and institutional, program and
  academic-unit guidelines; CNA accreditation procedure guidance (2026); updated aspects to evaluate
  and master tables; Acuerdo CESU 02 de 2020 and its legacy/transition framework; other
  previous instruments whose continued application must be validated.
- **MEN:** Decreto 1075 de 2015; Decreto 1330 de 2019; Decreto 529 de 2024; Decreto 1427 de 2025 and
  its transitional provisions; Resolución 015224 de 2020 where applicable; other laws, decrees
  and resolutions.

This list is a starting reference taken from the project brief, **not** a verified statement of what
is currently in force. Anything that cannot be fully validated must be stored as
`pending_validation` and called out for institutional or legal review.
