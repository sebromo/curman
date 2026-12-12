"""Read-side queries for the evaluation engine."""

from typing import Any

from .models import Evaluation, EvaluationCriterion


def progress(evaluation: Evaluation) -> dict[str, Any]:
    """Scoring progress over leaf criteria, and the work of each evaluator."""
    criteria = list(EvaluationCriterion.objects.filter(model=evaluation.model_id))
    parents = {c.parent_id for c in criteria if c.parent_id}
    leaves = [c for c in criteria if c.pk not in parents]
    scores = {s.criterion_id: s for s in evaluation.scores.select_related("evaluator")}
    scored = not_applicable = 0
    missing: list[str] = []
    by_evaluator: dict[str, int] = {}
    for leaf in leaves:
        score = scores.get(leaf.pk)
        if score is None or (score.applicable and score.value is None):
            missing.append(leaf.code)
            continue
        if score.applicable:
            scored += 1
        else:
            not_applicable += 1
        name = score.evaluator.username
        by_evaluator[name] = by_evaluator.get(name, 0) + 1
    total = len(leaves)
    done = scored + not_applicable
    return {
        "leaf_count": total,
        "scored": scored,
        "not_applicable": not_applicable,
        "missing": missing,
        "percent": round(done * 100 / total, 1) if total else 0.0,
        "by_evaluator": [{"evaluator": k, "count": v} for k, v in sorted(by_evaluator.items())],
        "active_assignments": evaluation.assignments.filter(is_active=True).count(),
    }
