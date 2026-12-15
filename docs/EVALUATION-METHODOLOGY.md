# Evaluation methodology (scoring engine)

This document describes what `backend/apps/evaluation_engine` implements. The engine is a
general, configurable calculator. It does **not** contain the CNA's or any institution's scoring
rules. Criteria, weights, scale, levels, bands and the policy for missing scores are data that an
authorized user enters and publishes. Whether a given configuration matches an official
methodology is an institutional decision that must be validated before use (see
"Pending validation").

## Concepts

| Concept | Meaning |
| --- | --- |
| Evaluation model | A versioned structure (`code` + `version`). A draft is editable. A published version is immutable, so a change means `new-version`, which copies criteria, levels and bands into a new draft. |
| Criterion | A node of a weighted tree (for example factor → characteristic → aspect). It can point to a regulatory `FrameworkNode`. Weights are percentages of their siblings. |
| Scale | `scale_min`–`scale_max`, plus `decimals` for presentation. |
| Scale levels (optional) | Discrete values with descriptors (for example 1 "No se cumple" … 5 "Se cumple plenamente"). When a model defines levels, every score must be one of their values. |
| Result bands (optional) | Inclusive, non-overlapping ranges that interpret a total qualitatively. A total outside every band has no interpretation. The engine never invents one. |
| Missing-score policy | `ignore` (exclude and redistribute weight), `zero` (count as the scale minimum) or `error` (refuse to calculate). |
| Evaluation | One application of a published model to an organizational unit and period. |
| Evaluator assignment | Optional. Once an evaluation has an active assignment, only assigned evaluators can score. An assignment covers either all criteria or one criterion and its descendants. Assignments are ended, never deleted. |
| Result | An immutable calculation with a full snapshot. |

## Publication checks

A model can be published only when all of the following hold:

1. It has criteria.
2. Sibling weights sum to 100 at every level, within `weight_tolerance`.
3. Every scale level lies inside the scale.
4. Every result band lies inside the scale. (Overlapping bands cannot exist at all: the database
   refuses them when they are saved, constraint `eval_band_no_overlap`.)

## Calculation (`calculation.py`, `CALCULATION_VERSION = 1`)

The calculation is a pure function with no database access and no user-supplied code:

- **Leaf value.** A leaf's value is its score, within the scale. A leaf marked not applicable is
  excluded. A missing leaf is handled by the model's missing-score policy.
- **Parent value.** A parent's value is the weighted average of its *included* children:
  `Σ(value × weight) / Σ(weight of included children)`. Excluded children never penalize a
  parent; their weight is redistributed among the included siblings. A parent with no included
  children is itself excluded.
- **Total.** The total is the same weighted average over the top-level criteria.
- **Arithmetic and rounding.** Arithmetic is exact (`Decimal`). Only the presented total is
  rounded, half-up, to `decimals`.

Worked example: F1 (60 %) has children C1 (50 %) = 4 and C2 (50 %) = 4, and F2 (40 %) = 2.
F1 = 4, so the total = (4·60 + 2·40) / 100 = 3.20. With bands "bajo" 1–2.99 and "alto" 3–5, the
result is interpreted as "alto".

## Reproducibility and control

- Every calculation stores a snapshot containing:
  - the calculation version;
  - the model code and version, its scale and its policy;
  - every criterion with its weight;
  - every score with its narrative;
  - the levels and bands;
  - each node's computed value and inclusion note;
  - the total and its band.

  Results are immutable and numbered.
- A calculation while the evaluation is open is provisional. Closing the evaluation stores the
  final result. Recalculating a closed evaluation needs the `recalculate_evaluation` permission
  and a written reason, and it adds a new result instead of overwriting the old one.
- Scoring, assignment, calculation and closing are audited. Scores record the evaluator.
- Authorization works by permission over the evaluated unit (`change_evaluation` to score,
  `assign_evaluator`, `close_evaluation`, `recalculate_evaluation`, `publish_evaluationmodel`).

## Pending validation (institutional/legal)

- The actual CNA weighting of factors and characteristics, the descriptors of each scale level
  and the cut points of qualitative bands (for example "se cumple plenamente / en alto grado /
  aceptablemente…") must come from the institution's adopted methodology. The engine stores them;
  it does not supply them.
- Whether not-applicable criteria should redistribute weight (the engine's behavior) or be
  treated differently is a methodological decision. Configure the model accordingly, or record
  the deviation.
- Aggregating several evaluators per criterion (for example averaging the ratings of a panel) is
  **not implemented**. Each criterion has one current score, and the last authorized evaluator to
  save it is recorded.
