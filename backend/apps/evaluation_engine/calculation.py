"""Pure weighted-score calculation. No database access, no user-supplied code.

Each parent value is the weighted average of its *included* children, so excluded children
(not applicable, or missing under the "ignore" policy) never penalize the result: their weight is
redistributed. Intermediate math is exact (Decimal); values are rounded only for presentation.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CALCULATION_VERSION = 1


class MissingScoresError(Exception):
    def __init__(self, codes: list[str]) -> None:
        super().__init__(", ".join(codes))
        self.codes = codes


class ScoreOutOfRangeError(Exception):
    pass


@dataclass(frozen=True)
class CriterionInput:
    id: int
    parent_id: int | None
    code: str
    name: str
    weight: Decimal


@dataclass(frozen=True)
class ScoreInput:
    value: Decimal | None
    applicable: bool = True


@dataclass
class NodeResult:
    value: Decimal | None
    included: bool
    note: str = ""
    children_weight: Decimal | None = None


@dataclass
class CalculationOutput:
    total: Decimal | None
    nodes: dict[int, NodeResult] = field(default_factory=dict)


def quantize(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def calculate(
    *,
    criteria: list[CriterionInput],
    scores: dict[int, ScoreInput],
    scale_min: Decimal,
    scale_max: Decimal,
    missing_policy: str,
) -> CalculationOutput:
    children: dict[int | None, list[CriterionInput]] = {}
    for c in criteria:
        children.setdefault(c.parent_id, []).append(c)
    nodes: dict[int, NodeResult] = {}
    missing: list[str] = []

    def aggregate(items: list[CriterionInput]) -> tuple[Decimal | None, Decimal]:
        total_weight, weighted = Decimal(0), Decimal(0)
        for item in items:
            result = visit(item)
            if result.included and result.value is not None:
                total_weight += item.weight
                weighted += result.value * item.weight
        if total_weight == 0:
            return None, total_weight
        return weighted / total_weight, total_weight

    def visit(item: CriterionInput) -> NodeResult:
        kids = children.get(item.id)
        if kids:
            value, weight = aggregate(kids)
            result = NodeResult(value, value is not None, children_weight=weight)
        else:
            score = scores.get(item.id)
            if score is not None and not score.applicable:
                result = NodeResult(None, False, "not_applicable")
            elif score is None or score.value is None:
                if missing_policy == "zero":
                    result = NodeResult(scale_min, True, "missing_as_minimum")
                else:
                    missing.append(item.code)
                    result = NodeResult(None, False, "missing")
            else:
                if not scale_min <= score.value <= scale_max:
                    raise ScoreOutOfRangeError(item.code)
                result = NodeResult(score.value, True)
        nodes[item.id] = result
        return result

    total, _weight = aggregate(children.get(None, []))
    if missing and missing_policy == "error":
        raise MissingScoresError(missing)
    return CalculationOutput(total, nodes)


def explain(output: CalculationOutput, decimals: int) -> dict[str, Any]:
    return {
        str(node_id): {
            "value": None if n.value is None else str(quantize(n.value, decimals)),
            "included": n.included,
            "note": n.note,
        }
        for node_id, n in output.nodes.items()
    }
