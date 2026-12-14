# Regulatory framework

Colombian higher-education regulation (CNA, CESU, MEN) changes over time. CurMan therefore treats a
framework as **versioned, verified data** interpreted by a generic engine — never as rules in code.
The bundled Colombia baseline is reusable regulatory reference data, not an organization's profile,
branding or organizational structure; validate its content locally before relying on it.

## Principles

1. **Data-driven.** Factors, characteristics, aspects, weights, requirements, procedures and
   applicability rules are rows, not Python or React code. Node types (levels of the hierarchy) and
   process types are also data.
2. **Versioned.** A `FrameworkVersion` has effective dates, sources, transitional provisions and
   may supersede another version. Old versions are never overwritten.
3. **Reproducible.** Processes and evaluations must reference the exact version used. A new
   version must never alter an existing process (the referencing models arrive with the
   self-evaluation / accreditation / registration modules).
4. **Verified.** Content carries a verification status; only validated content may be published
   or used by the applicability engine (except in an explicitly provisional preview).
5. **No code change for ordinary updates.** New instruments, versions and rules are loaded as
   dataset files or entered through administration, reviewed, validated and published.
6. **Original wording is authoritative.** English text is an explicit, non-authoritative `*_en`
   translation. Source documents keep their official language.

## Data model (`backend/apps/regulatory_framework`)

| Model | Purpose |
| --- | --- |
| `RegulatoryInstrument` | Law, decree, resolution, agreement, guideline…: authority, type, number/year, official name, issue/publication/effective dates, official-gazette reference, official URL, **source kind** (official instrument / official guidance / institutional interpretation), legal status, verification status, provenance notes |
| `InstrumentSource` | Each place the instrument's text was consulted: URL, publisher, **access kind** (official publisher / official compilation / secondary copy), access date, notes |
| `InstrumentDocument` | A stored copy of the instrument's text: private file, **SHA-256**, size, where it was obtained (official publisher / official compilation / secondary copy), publisher, URL, access date, uploader; and, once, who verified it, when and what was checked. The file, checksum and provenance never change; a verified record cannot be edited or withdrawn; documents are never deleted |
| `InstrumentRelation` | Directed relation between instruments: amends, repeals, replaces, supersedes, implements, develops, references |
| `RegulatoryFramework` | A family of structures (e.g. a CNA model) with domain (`cna`, `men`, `other`) |
| `FrameworkVersion` | A dated version: status, verification status, effective period, supersession, instruments (sources), transitional provisions, publisher and timestamp |
| `FrameworkNodeType` / `FrameworkNode` | Data-defined hierarchy and its elements, each traceable to a source instrument and reference (article, page) |
| `ProcessType` | A kind of procedure (e.g. accreditation renewal), by domain |
| `ApplicabilityRule` | Which version governs a process type, by subject (program/institution/any), date basis (filing date / process start), date range, effect (mandatory/optional), priority, source instrument and reference, and **basis**: direct reading of the text or institutional interpretation |
| `ImportBatch` | Append-only record of each dataset import: file, SHA-256, actor, counts, changes and conflicts |
| `VerificationEvent` | Append-only history of verification-status changes (from, to, justification, actor, time) |

Status values (`VersionStatus`): `draft → in_review → published → superseded` (a version in review
can be returned to draft with a justification). Verification (`VerificationStatus`):
`pending_validation`, `institutionally_validated`, `officially_verified`.

### Guarantees enforced

- Database constraints: ordered effective periods and rule ranges; a published/superseded version
  must have `published_at`, an effective date and non-pending verification; no self-supersession
  or self-relation; unique version labels, node codes, instrument identities and source URLs; a
  verification event targets exactly one record.
- A **published version and its structure are immutable** (model guards read the stored status).
  Publication (`services.publish_version`, transactional, row-locked) supersedes the previous
  version atomically and requires, at the **configured verification standard**: the version, every
  structure element, every source instrument cited by the version (at least one) and every
  instrument cited by its structure. Every one of those instruments must also have **source
  provenance**: an established legal status (not `unverified`), an issue date and at least one
  **verified stored copy** of its text (`InstrumentDocument`). A URL or a secondary copy does
  not by itself establish legal authenticity or current validity. `selectors.publication_blockers`
  lists what is missing; the API exposes it on each draft/in-review version.
- **Source documents** (`services.add_instrument_document`, `verify_instrument_document`): uploads
  go through the same validation as evidence (`common/uploads.py`: allow-list narrowed to PDF,
  DOCX and TXT, size limit, magic bytes, structural inspection) and are stored privately under a
  random name with their SHA-256; the same file cannot be recorded twice for an instrument.
  Verification needs `validate_content` and a justification (what was compared: complete
  wording, dates, legal status); the stored file is re-hashed first and a copy whose bytes no
  longer match its checksum cannot be verified. By default the uploader cannot verify their own
  copy (`CURMAN_REGULATORY_SEPARATE_SOURCE_VERIFIER`, institutional decision). Upload,
  verification and every download are audited.
- An instrument can be marked **officially verified** only when it has a verified copy obtained
  from the official publisher or an official legal compilation.
- **Verification standard** (`CURMAN_REGULATORY_MIN_VERIFICATION`, institutional decision):
  `institutionally_validated` (default) or `officially_verified`. It governs publication and
  official applicability answers; an invalid value stops the application at startup.
- A **validated applicability rule is immutable**: changes need a new rule; the old one is
  deactivated (never deleted), with a justification.
- Verification changes happen only through `services.set_verification_status`: permission
  `regulatory_framework.validate_content`, a mandatory justification, an appended
  `VerificationEvent` and an audit record. Marking content **officially verified** additionally
  needs `regulatory_framework.verify_officially`: validating the institution's reading of a
  document and confirming its legal authenticity and current validity are separate
  responsibilities. The admin shows verification status read-only and refuses to edit validated
  instruments and nodes (return them to pending first, which is recorded).
- Import and verification history cannot be modified or deleted through the ORM or the admin.
- Every write service checks permissions with `access_control.services.require` and is audited.

## Dataset import

`manage.py load_regulatory_dataset [path] --actor <username> [--dry-run]` (default path:
`backend/apps/regulatory_framework/data/baseline-co.json`). The actor needs
`regulatory_framework.import_dataset`. The import runs in one transaction:

- Everything created is `pending_validation`; versions are created as drafts. A dataset **cannot
  set a verification status** and nothing is ever published by an import.
- Natural keys (instrument authority/type/number/year, framework code, version label, node code,
  rule code, process-type code) make re-runs idempotent; a run without changes is recorded as
  `unchanged`.
- Pending records in draft versions are updated from the file. Validated records, or nodes of a
  version that is no longer a draft, are **never overwritten**: differences are reported as
  conflicts. Records missing from the file are reported, never deleted.
- Malformed files (unknown fields, bad dates/choices, unknown references) abort the whole import.

File format (JSON object): `dataset` (`code`, `version`, `description`), `instruments` (each with a
local `key` and `sources`), `relations` (by instrument key), `process_types`, `frameworks` (with
`node_types` and `versions`, each version with `instruments`, optional `supersedes` label and
`nodes` referencing node-type codes, parent codes and source instrument keys), and `rules`
(referencing process-type codes, `framework:label` versions and instrument keys). See the bundled
baseline for a complete example.

## Applicability engine (`applicability.py`)

`resolve(process_type_code, reference_date, subject_kind, date_basis, include_unvalidated,
pinned_version_id, as_of)` interprets the active rules:

1. Candidates: same process type and date basis, subject equal or `any`, reference date inside
   the rule's range.
2. A rule is **excluded** (reported with the reason `rule_not_validated`, `source_not_validated`
   or `version_not_published`) when the rule or its source instrument is below the verification
   standard or its version is not published/superseded — unless `include_unvalidated` is set, in
   which case the result is flagged **provisional**. Results whose decisive rules are
   institutional interpretations are flagged **interpretive**.
   **Legal status:** the rule's source instrument must be in force on `as_of` (the date the
   question is asked, default today). It is *not* checked against the reference date, because
   transitional provisions of a newer instrument legitimately govern processes filed before it
   existed. Reasons: `source_not_yet_in_force`, `source_no_longer_in_force` (repealed/superseded,
   or past its `effective_until`), `source_end_date_unknown` (repealed/superseded without an end
   date — someone must record it). An `unverified` legal status adds the warning
   `source_legal_status_unverified`.
3. Mandatory rules win; the lowest priority number decides; two decisive rules pointing to
   different versions give `ambiguous`.
4. Optional rules only: one version resolves; several give `choice_required`.
5. No rule: `no_rule` — the engine never guesses.

When a pinned version is supplied, the result reports whether the current answer differs; it never
changes the pin (processes keep the version they started with).

**Recorded answers** (`ResolutionRecord`, append-only): `POST resolutions/record/` (permission
`add_resolutionrecord`) computes the answer and stores the question, the answer, the verification
standard in force and a self-contained snapshot of every rule considered or excluded. Later rule
or status changes never alter a record. Quality processes record the answer they used when they
pin a version.

## API (`/api/v1/regulatory/`, module `regulatory_framework`, institution-wide scope)

Read: `instruments/` (with sources, stored documents and relations), `documents/` and
`documents/{id}/download/` (`view_instrumentdocument`; the file is served only through this
authorized, audited endpoint), `frameworks/`, `versions/` (with node counts) and
`versions/{id}/tree/`, `nodes/`, `process-types/`, `rules/`, `rules/resolve/`, `resolutions/`,
`imports/`, `verification-events/`. **Editing** (`POST`/`PATCH` on instruments, frameworks,
versions, nodes, rules and process types, with the model's add/change permission) goes through
`editorial.save_content`: verification and publication fields are never writable; editing content
that was validated returns it to `pending_validation` and appends a verification event; the model
guards still refuse edits to published versions, their structure and validated rules (create a new
rule and deactivate the old one). Actions: `POST …/{id}/verify/` on instruments, versions, nodes and rules
(`validate_content`), `versions/{id}/submit/` and `return-to-draft/` (`change_frameworkversion`),
`versions/{id}/publish/` (`publish_frameworkversion`), `instruments/{id}/documents/` (multipart
upload, `add_instrumentdocument`), `documents/{id}/verify/` (`validate_content`),
`rules/{id}/set-active/`
(`change_applicabilityrule`). The default role `regulatory_steward` holds every module permission
except `verify_officially`, which is granted explicitly to whoever the institution designates.

The **Regulatory framework** screen lists instruments (with a provenance panel showing stored
copies, their checksums and verification, and forms to upload and verify copies), versions (with
structure, validation, review and publication actions), applicability rules, an applicability
check and the import history. Each value shows its verification status, and pending content is
labelled as not official.

## Bundled baseline (`data/baseline-co.json`, dataset version 2026-12-12.3)

Researched on 2026-12-12 (2026-12-12.2 adds confirmed metadata and rule bases; 2026-12-12.3 adds
characteristics, MEN quality conditions and derived end dates of the repealed CESU agreements).
Official texts of Res. 15224/2020, Res. 2265/2023 and Decreto 529/2024 could not be retrieved
(official PDFs unavailable, TLS error on Función Pública); their metadata stays as recorded. **Everything is `pending_validation`.** Sources are recorded per
instrument; several were read only in non-official copies (marked `secondary_copy`).

| Instrument | Key facts recorded | Notes |
| --- | --- | --- |
| Decreto 1075 de 2015 | 26 May 2015, D.O. 49.523 | Heavily amended; consult a current official compilation |
| Decreto 1330 de 2019 | 25 Jul 2019, D.O. 51.025 | Amends Decreto 1075 (qualified registration) |
| Decreto 0529 de 2024 | 29 Apr 2024, D.O. 52.742 | Amends Decreto 1075; pre-filing stage |
| Decreto 1427 de 2025 | 24 Dec 2025, D.O. 53.347 (26 Dec 2025) | Amends transitional art. 2.5.3.2.12.2 (pre-filing, 2027 deadlines); rules **not** loaded |
| Resolución 015224 de 2020 | 24 Aug 2020, D.O. 51.416 | Recorded as **repealed** by Res. 2265 de 2023 (per official compilations) |
| Resolución 002265 de 2023 | D.O. 52.309 (15 Feb 2023) | Sources disagree on its title/scope; possibly repealed by Decreto 529 de 2024 — unconfirmed |
| Acuerdo CESU 02 de 2020 | 1 Jul 2020 | Repealed by art. 73 of Acuerdo 01 de 2025; still governs requests filed before that took effect |
| Acuerdo CESU 04 de 2022 | Official title and publication (27 Jul 2022) from the MEN page; issue date unconfirmed (approved 1 Jul, compilation says 14 Jul) | Amended Acuerdo 02 de 2020; repealed by Acuerdo 01 de 2025 |
| Acuerdo CESU 01 de 2025 | 26 May 2025 (some analyses say 30 May), D.O. 53.131 (28 May 2025) | New model; program factors (art. 12) and institutional factors (art. 25) loaded |

Structure loaded: the 12 program factors with their 51 characteristics (art. 13) and the 12
institutional factors with their 41 characteristics (art. 26) of Acuerdo 01 de 2025, numbered
globally as in the agreement and extracted from a non-official copy. Long names were truncated
during extraction: those end in "…" and carry a note to complete the literal text from the
official source. No aspects or weights. The Acuerdo 02 de 2020 versions exist without structure.

MEN: framework `men-condiciones-calidad`, version `decreto-1330-2019`, with the 6 institutional
and 9 program quality conditions of Decreto 1330 de 2019 (compiled in Decreto 1075 de 2015,
arts. 2.5.3.2.3.1.x and 2.5.3.2.3.2.x). Article numbering and names must be checked against the
current official text (Decreto 529 de 2024 amended the chapter). The evaluation parameters of the
implementing resolution are **not** loaded (its legal status is unclear), and **no applicability
rules** are loaded for MEN procedures, so the engine answers `no_rule` for them until rules are
validated and loaded.

The end date of Acuerdos CESU 02 de 2020 and 04 de 2022 (2025-05-28) is **derived** from the entry
into force of Acuerdo 01 de 2025, which repeals them; it is marked as such in the provenance.

Applicability rules loaded (from Acuerdo 01 de 2025, arts. 68 and 72, for programs and
institutions): the new model applies to initial-conditions requests filed from 2026-01-01,
accreditation self-evaluation reports from 2027-01-01 and renewals from 2027-06-01; requests
filed up to 2025-05-28 (before entry into force) keep Acuerdo 02 de 2020. Art. 68 rules are marked
as direct readings of the text; the art. 72 cut-off date is marked as an interpretation (derived
from the publication date and the entry-into-force clause). **The period between
entry into force (2025-05-29) and each art. 68 date has no rule**: the engine answers `no_rule`
until the institution decides, with legal advice, how that period is handled.

Not loaded and not verified: the CNA guidelines reportedly approved by the CESU on 16 Dec 2025;
CNA procedure guidance (2026); aspects and weights of both models; MEN evaluation parameters;
MEN applicability and pre-filing transition rules; Ley 30 de 1992, Ley 1188 de 2008 and other instruments.

## Open decisions (need institutional or legal validation)

- How to treat the gap periods described above (the engine will not decide them).
- Whether published versions of the same framework may have overlapping effective periods
  (legitimate during transitions; no constraint is enforced yet).
- Whether source-document verification must always be done by a second person (default: yes).
- Who holds `verify_officially`, and whether the verification standard should be raised to
  `officially_verified` (configurable today; default `institutionally_validated`).

## Not implemented yet

- The bundled baseline carries no stored source documents: every instrument must receive a
  verified copy before any version citing it can be published.
- Aspects, weights and scoring configuration for the loaded models (scoring is configured in the
  evaluation engine per institution).
- Editing forms in the SPA exist for instruments only; other content is edited through the API,
  or datasets (the Django admin is available in development only).
- Impact analysis between versions and formal approval records beyond the verification history.
